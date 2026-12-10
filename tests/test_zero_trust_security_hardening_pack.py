"""Contract tests for the zero-trust-security-hardening pack.

Hermetic, standard library only. The repo root is resolved from this
file's location via ``Path(__file__).resolve().parents[1]``, so the
suite runs from any working directory. Pack discovery is dynamic
(glob for ``*/manifest.json`` under the root); no total pack count is
hardcoded anywhere in this file.

Checks mirror tools/incodafab.py and the live pack on disk: manifest
slug and oracle_kind, all five layers present and non-empty, compiled
INCODA.md byte-for-byte against the validator recompile of the layers,
manifest hashes and token estimate within the 15000 token ceiling,
bench/dev.jsonl and bench/unseen.jsonl each holding at least five
valid JSON rows with one consistent schema key set, CATALOG.json
containing this slug with fields matching the manifest, and zero
U+2014 em dashes in pack md/json/jsonl text files.
"""

import hashlib
import json
import pathlib
import re
import unicodedata
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SLUG = "zero-trust-security-hardening"
PACK_DIR = ROOT / SLUG

REQUIRED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)

BENCH_FILES = ("dev.jsonl", "unseen.jsonl")
BENCH_SPLITS = ("dev", "unseen")
MIN_TASKS_PER_FILE = 5

EXPECTED_BENCH_KEYS = {"id", "prompt", "oracle_kind", "oracle_spec"}

# Exact key set of the live zero-trust-security-hardening manifest.
EXPECTED_MANIFEST_KEYS = {
    "actual_tokens_est",
    "byte0_sha256",
    "domain",
    "layers_sha256",
    "license",
    "metrics",
    "oracle_kind",
    "schema",
    "sidora_eligible",
    "slug",
    "status",
    "target_models",
    "tier",
    "title",
    "token_budget",
    "used_by",
    "version",
    "visibility",
}

EXPECTED_METRIC_KEYS = {
    "baseline_dev_pass",
    "adapted_dev_pass",
    "baseline_unseen_pass",
    "adapted_unseen_pass",
    "lift_pp",
    "last_eval_ts",
}

EM_DASH = chr(0x2014)
EM_DASH_BYTES = EM_DASH.encode("utf-8")

HOST_PATHS = ("/data/", "/home/", "/root/", "/Users/")

TEXT_SUFFIXES = {".md", ".json", ".jsonl", ".txt"}

TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
TOKEN_CEILING = 15000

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

EXPECTED_PACK_FILES = (
    "manifest.json",
    "INCODA.md",
    "bench/dev.jsonl",
    "bench/unseen.jsonl",
    "layers/00-persona.md",
    "layers/01-rules.md",
    "layers/02-skills.md",
    "layers/03-tools-scripts.md",
    "layers/04-exemplars.md",
)


def load_manifest():
    return json.loads((PACK_DIR / "manifest.json").read_text(encoding="utf-8"))


def discover_manifest_slugs():
    """Dynamic discovery: slugs of every pack dir holding a manifest."""
    return sorted(
        p.parent.name for p in ROOT.glob("*/manifest.json") if p.is_file()
    )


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
        f"[INCODA-PREFIX: {SLUG} | v{ver} | tier={tier} | "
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


def pack_text_files():
    if not PACK_DIR.is_dir():
        return []
    return sorted(
        p
        for p in PACK_DIR.rglob("*")
        if p.is_file() and p.suffix.lower() in TEXT_SUFFIXES
    )


def load_bench_rows(bench_name):
    path = PACK_DIR / "bench" / bench_name
    rows = []
    for lineno, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        rows.append((lineno, json.loads(line)))
    return rows


class TestZeroTrustPackStructure(unittest.TestCase):
    def test_hermetic_root_and_dynamic_manifest_discovery(self):
        # Hermetic root: derived from this file, never from the cwd.
        self.assertEqual(ROOT, pathlib.Path(__file__).resolve().parents[1])
        self.assertTrue(ROOT.is_dir(), f"repo root missing: {ROOT}")
        self.assertEqual(PACK_DIR.parent, ROOT)
        # Dynamic discovery: no hardcoded total pack count.
        discovered = discover_manifest_slugs()
        self.assertTrue(discovered, "no pack manifests discovered under root")
        self.assertEqual(
            len(discovered),
            len(set(discovered)),
            "duplicate pack slugs discovered",
        )
        self.assertIn(SLUG, discovered, f"{SLUG} not found by manifest discovery")
        self.assertTrue(
            (ROOT / SLUG / "manifest.json").is_file(),
            f"{SLUG}: missing manifest.json",
        )

    def test_pack_directory_and_required_artifacts_exist(self):
        self.assertTrue(PACK_DIR.is_dir(), f"{SLUG}: pack directory missing at {PACK_DIR}")
        self.assertEqual(PACK_DIR.name, SLUG)
        for rel in ("manifest.json", "INCODA.md", "layers", "bench"):
            self.assertTrue((PACK_DIR / rel).exists(), f"{SLUG}: missing {rel}")

    def test_manifest_parses_and_matches_pack_directory(self):
        manifest_path = PACK_DIR / "manifest.json"
        self.assertTrue(manifest_path.is_file(), f"{SLUG}: missing manifest.json")
        raw = manifest_path.read_bytes()
        self.assertGreater(len(raw), 0, f"{SLUG}: manifest.json is empty")
        self.assertNotIn(EM_DASH_BYTES, raw, f"{SLUG}: manifest.json contains U+2014")
        try:
            manifest = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            self.fail(f"{SLUG}: manifest.json does not parse: {exc}")
        self.assertIsInstance(manifest, dict, f"{SLUG}: manifest.json is not a JSON object")
        self.assertEqual(set(manifest.keys()), EXPECTED_MANIFEST_KEYS)
        self.assertEqual(manifest.get("slug"), SLUG, "manifest slug must equal pack directory")
        self.assertEqual(manifest.get("slug"), PACK_DIR.name)
        self.assertEqual(manifest.get("schema"), "mogos.incoda/2.1")
        # Actual oracle_kind and identity fields of this pack on disk.
        self.assertEqual(manifest.get("oracle_kind"), "json_schema")
        self.assertIn(manifest.get("oracle_kind"), SUPPORTED_ORACLES)
        self.assertEqual(manifest.get("tier"), "standard")
        self.assertEqual(manifest.get("domain"), "zero_trust_security")
        self.assertEqual(manifest.get("visibility"), "open_cleanroom")
        self.assertEqual(manifest.get("license"), "Apache-2.0")
        self.assertIn(manifest.get("status"), {"candidate", "verified", "ceiling_needs_harder_bench", "promoted"})
        for key in ("title", "version", "domain", "oracle_kind"):
            self.assertIsInstance(manifest.get(key), str, f"{SLUG}: manifest {key} is not a string")
            self.assertTrue(manifest[key].strip(), f"{SLUG}: manifest {key} is empty")
        self.assertTrue(
            str(manifest["title"]).startswith("Zero Trust Security Hardening"),
            f"unexpected manifest title: {manifest['title']!r}",
        )
        tier = manifest.get("tier")
        self.assertIn(tier, TIER_CEILINGS, f"{SLUG}: tier {tier!r} is not allowlisted")
        # bool is never an int: validator uses type(x) is int.
        budget = manifest.get("token_budget")
        self.assertIs(type(budget), int, f"{SLUG}: token_budget is not an int")
        self.assertGreater(budget, 0, f"{SLUG}: token_budget must be positive")
        self.assertLessEqual(
            budget,
            TIER_CEILINGS[tier],
            f"{SLUG}: token_budget {budget} exceeds tier {tier!r} ceiling {TIER_CEILINGS[tier]}",
        )
        self.assertLessEqual(budget, TOKEN_CEILING)
        self.assertIsInstance(manifest.get("target_models"), list)
        self.assertTrue(manifest["target_models"], "target_models is empty")
        self.assertTrue(
            all(isinstance(m, str) and m.strip() for m in manifest["target_models"]),
            "target_models entries must be non-empty strings",
        )
        self.assertIsInstance(manifest.get("used_by"), list)
        self.assertTrue(manifest["used_by"], "used_by is empty")
        self.assertIsInstance(manifest.get("metrics"), dict)
        self.assertTrue(EXPECTED_METRIC_KEYS.issubset(set(manifest["metrics"].keys())))
        for field in ("byte0_sha256", "layers_sha256"):
            value = manifest.get(field)
            self.assertIsInstance(value, str, f"{field} is not a string")
            self.assertIsNotNone(
                HEX64_RE.fullmatch(value), f"{field} is not a sha256 hex digest"
            )
        self.assertEqual(manifest["byte0_sha256"], manifest["layers_sha256"])

    def test_manifest_hashes_and_token_estimate_match_incoda(self):
        manifest = load_manifest()
        incoda_path = PACK_DIR / "INCODA.md"
        self.assertTrue(incoda_path.is_file(), f"{SLUG}: missing INCODA.md")
        raw = incoda_path.read_bytes()
        actual_sha = hashlib.sha256(raw).hexdigest()
        compiled, layer_names = compile_layers_bytes(manifest)
        self.assertEqual(layer_names, list(REQUIRED_LAYERS))
        self.assertEqual(compiled, raw, "INCODA.md out of sync with layers/")
        compiled_sha = hashlib.sha256(compiled).hexdigest()
        for key, expected in (
            ("byte0_sha256", actual_sha),
            ("layers_sha256", compiled_sha),
        ):
            value = manifest.get(key)
            self.assertIsInstance(value, str, f"{key} is not a string")
            self.assertIsNotNone(HEX64_RE.fullmatch(value), f"{key} is not hex64")
            self.assertEqual(value, expected, f"{key} does not match expected sha256")
        self.assertEqual(manifest["byte0_sha256"], manifest["layers_sha256"])
        # Token estimate: validator parity and the 15000 ceiling.
        actual = manifest.get("actual_tokens_est")
        self.assertIs(type(actual), int, "actual_tokens_est is not an int")
        self.assertGreater(actual, 0)
        tok_est = est_tokens(raw.decode("utf-8"))
        self.assertEqual(actual, tok_est)
        tier = manifest["tier"]
        self.assertLessEqual(actual, min(manifest["token_budget"], TIER_CEILINGS[tier]))
        self.assertLessEqual(tok_est, TIER_CEILINGS[tier])
        self.assertLessEqual(tok_est, TOKEN_CEILING)

    def test_layers_exist_and_are_non_empty(self):
        layers_dir = PACK_DIR / "layers"
        self.assertTrue(layers_dir.is_dir(), f"{SLUG}: missing layers/ directory")
        present = sorted(p.name for p in layers_dir.glob("*.md") if p.is_file())
        self.assertEqual(present, sorted(REQUIRED_LAYERS))
        for name in REQUIRED_LAYERS:
            with self.subTest(layer=name):
                layer = layers_dir / name
                self.assertTrue(layer.is_file(), f"{SLUG}: missing layers/{name}")
                raw = layer.read_bytes()
                self.assertGreater(len(raw), 0, f"{SLUG}: layers/{name} is empty (0 bytes)")
                self.assertNotIn(EM_DASH_BYTES, raw, f"{SLUG}: layers/{name} contains U+2014")
                text = raw.decode("utf-8")
                self.assertTrue(text.strip(), f"{SLUG}: layers/{name} has no non-whitespace content")

    def test_layer03_names_compile_command_for_this_slug(self):
        layer03 = (PACK_DIR / "layers" / "03-tools-scripts.md").read_text(encoding="utf-8")
        self.assertIn(f"python3 tools/incodafab.py pack --slug {SLUG}", layer03)
        self.assertIn("test_zero_trust_security_hardening_pack", layer03)

    def test_incoda_exists_non_empty_and_contains_layers_in_order(self):
        manifest = load_manifest()
        incoda_path = PACK_DIR / "INCODA.md"
        self.assertTrue(incoda_path.is_file(), f"{SLUG}: missing INCODA.md")
        raw = incoda_path.read_bytes()
        self.assertGreater(len(raw), 0, f"{SLUG}: INCODA.md is empty (0 bytes)")
        self.assertNotIn(EM_DASH_BYTES, raw, f"{SLUG}: INCODA.md contains U+2014")
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "INCODA.md has a UTF-8 BOM")
        self.assertNotIn(b"\r", raw, "INCODA.md contains CR (LF only)")
        self.assertTrue(raw.endswith(b"\n"), "INCODA.md must end with LF")
        self.assertFalse(raw.endswith(b"\n\n"), "INCODA.md must end with exactly one LF")
        text = raw.decode("utf-8")
        self.assertTrue(text.strip(), f"{SLUG}: INCODA.md has no non-whitespace content")
        self.assertEqual(unicodedata.normalize("NFC", text), text, "INCODA.md is not NFC")
        lines = text.splitlines()
        expected_header = (
            f"[INCODA-PREFIX: {SLUG} | v{manifest.get('version')} | "
            f"tier={manifest.get('tier')} | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
        )
        self.assertEqual(lines[0], expected_header)
        self.assertEqual(lines[-1].strip(), "[INCODA-END]", f"{SLUG}: final line must be [INCODA-END]")
        # Byte-for-byte reflection of the layers (validator recompile).
        compiled, _names = compile_layers_bytes(manifest)
        self.assertEqual(raw, compiled, "INCODA.md does not reflect layers/ byte-for-byte")
        cursor = 0
        for name in REQUIRED_LAYERS:
            marker = f"<!-- LAYER: {name} -->"
            idx = text.find(marker, cursor)
            self.assertNotEqual(idx, -1, f"{SLUG}: INCODA.md missing marker for {name} in order")
            if idx == -1:
                continue
            layer_text = (PACK_DIR / "layers" / name).read_text(encoding="utf-8").strip()
            self.assertTrue(layer_text, f"{SLUG}: layers/{name} is empty after strip")
            body_idx = text.find(layer_text, idx)
            self.assertNotEqual(
                body_idx,
                -1,
                f"{SLUG}: INCODA.md does not contain layers/{name} content after its marker",
            )
            cursor = body_idx + len(layer_text) if body_idx != -1 else idx + len(marker)

    def test_bench_files_have_at_least_five_valid_rows_with_consistent_keys(self):
        manifest = load_manifest()
        manifest_oracle = manifest.get("oracle_kind")
        self.assertEqual(manifest_oracle, "json_schema")
        incoda_low = (PACK_DIR / "INCODA.md").read_text(encoding="utf-8").lower()
        seen_ids = {}
        seen_prompts = {}
        key_sets = set()
        for bench_name in BENCH_FILES:
            with self.subTest(bench=bench_name):
                bench_path = PACK_DIR / "bench" / bench_name
                self.assertTrue(bench_path.is_file(), f"{SLUG}: missing bench/{bench_name}")
                raw = bench_path.read_bytes()
                self.assertGreater(len(raw), 0, f"{SLUG}: bench/{bench_name} is empty (0 bytes)")
                self.assertNotIn(EM_DASH_BYTES, raw, f"{SLUG}: bench/{bench_name} contains U+2014")
                split = bench_name[:-len(".jsonl")] if bench_name.endswith(".jsonl") else bench_name
                tasks = []
                for lineno, task in load_bench_rows(bench_name):
                    with self.subTest(bench=bench_name, line=lineno):
                        self.assertIsInstance(
                            task, dict, f"{SLUG}: bench/{bench_name} line {lineno} is not a JSON object"
                        )
                        # Consistent schema keys: exactly the pinned set, every row.
                        self.assertEqual(
                            set(task.keys()),
                            EXPECTED_BENCH_KEYS,
                            f"{SLUG}: bench/{bench_name} line {lineno} schema keys differ",
                        )
                        key_sets.add(frozenset(task.keys()))
                        task_id = task.get("id")
                        self.assertIsInstance(
                            task_id, str, f"{SLUG}: bench/{bench_name} line {lineno} missing string id"
                        )
                        self.assertTrue(str(task_id).strip(), f"{SLUG}: bench/{bench_name} line {lineno} empty id")
                        self.assertTrue(
                            str(task_id).startswith(f"{split}-"),
                            f"{SLUG}: bench/{bench_name} id lacks {split}- prefix: {task_id!r}",
                        )
                        prompt = task.get("prompt")
                        self.assertIsInstance(
                            prompt, str, f"{SLUG}: bench/{bench_name} line {lineno} missing string prompt"
                        )
                        self.assertTrue(str(prompt).strip(), f"{SLUG}: bench/{bench_name} line {lineno} empty prompt")
                        oracle_kind = task.get("oracle_kind")
                        self.assertIsInstance(oracle_kind, str, f"{SLUG}: oracle_kind is not a string")
                        self.assertTrue(oracle_kind.strip(), f"{SLUG}: oracle_kind is empty")
                        self.assertIn(oracle_kind, SUPPORTED_ORACLES)
                        self.assertEqual(oracle_kind, manifest_oracle)
                        self.assertIsInstance(task.get("oracle_spec"), dict)
                        self.assertTrue(task["oracle_spec"], "oracle_spec is empty")
                        required_keys = task["oracle_spec"].get("required_keys")
                        self.assertIsInstance(required_keys, list, "required_keys missing")
                        self.assertTrue(required_keys, "required_keys is empty")
                        self.assertTrue(
                            all(isinstance(k, str) and k.strip() for k in required_keys),
                            "required_keys entries must be non-empty strings",
                        )
                        for key in required_keys:
                            self.assertIn(key, prompt, f"prompt does not name required key {key!r}")
                        if split == "unseen":
                            prompt_key = prompt.strip().lower()[:48]
                            self.assertGreaterEqual(len(prompt_key), 48)
                            self.assertNotIn(prompt_key, incoda_low, "unseen prompt leaked into INCODA.md")
                        self.assertNotIn(
                            task_id,
                            seen_ids,
                            f"{SLUG}: task id {task_id!r} duplicated or leaked across bench files",
                        )
                        seen_ids[task_id] = bench_name
                        self.assertNotIn(
                            prompt,
                            seen_prompts,
                            f"{SLUG}: prompt for {task_id!r} duplicated across bench files",
                        )
                        seen_prompts[prompt] = task_id
                    tasks.append(task)
                self.assertGreaterEqual(
                    len(tasks),
                    MIN_TASKS_PER_FILE,
                    f"{SLUG}: bench/{bench_name} has {len(tasks)} rows, need at least {MIN_TASKS_PER_FILE}",
                )
        # One consistent schema key set across both files and every row.
        self.assertEqual(key_sets, {frozenset(EXPECTED_BENCH_KEYS)})
        self.assertTrue(
            set(seen_ids).isdisjoint(
                {tid for tid, src in seen_ids.items() if src == "unseen.jsonl"}
                & {tid for tid, src in seen_ids.items() if src == "dev.jsonl"}
            )
        )

    def test_catalog_contains_slug_and_matches_manifest(self):
        catalog_path = ROOT / "CATALOG.json"
        self.assertTrue(catalog_path.is_file(), "CATALOG.json missing at repo root")
        raw = catalog_path.read_bytes()
        self.assertGreater(len(raw), 0, "CATALOG.json is empty")
        self.assertNotIn(EM_DASH_BYTES, raw, "CATALOG.json contains U+2014")
        try:
            catalog = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            self.fail(f"CATALOG.json does not parse: {exc}")
        self.assertIsInstance(catalog, dict, "CATALOG.json is not a JSON object")
        packs = catalog.get("packs")
        self.assertIsInstance(packs, list, "CATALOG.json packs is not a list")
        self.assertTrue(packs, "CATALOG.json packs is empty")
        # Dynamic consistency: counts derive from the live catalog and
        # from on-disk discovery, never from a hardcoded total.
        self.assertEqual(catalog.get("pack_count"), len(packs))
        catalog_slugs = [p.get("slug") for p in packs if isinstance(p, dict)]
        self.assertEqual(len(catalog_slugs), len(set(catalog_slugs)), "duplicate slugs in CATALOG.json")
        self.assertIn(SLUG, catalog_slugs, f"{SLUG} missing from CATALOG.json")
        self.assertEqual(set(catalog_slugs), set(discover_manifest_slugs()))
        entries = [p for p in packs if isinstance(p, dict) and p.get("slug") == SLUG]
        self.assertEqual(len(entries), 1, f"expected exactly one CATALOG entry for {SLUG}")
        entry = entries[0]
        manifest = load_manifest()
        for field in ("title", "version", "tier", "domain", "oracle_kind", "byte0_sha256"):
            self.assertEqual(entry.get(field), manifest.get(field), f"CATALOG {field} differs from manifest")
        self.assertEqual(entry.get("schema"), manifest.get("schema"))
        self.assertEqual(entry.get("tokens_est"), manifest.get("actual_tokens_est"))
        self.assertIs(type(entry.get("tokens_est")), int)
        self.assertLessEqual(entry["tokens_est"], TOKEN_CEILING)
        self.assertEqual(entry.get("status"), manifest.get("status"))

    def test_no_em_dash_or_host_paths_in_any_pack_text_file(self):
        self.assertEqual(EM_DASH, chr(0x2014))
        self.assertTrue(PACK_DIR.is_dir(), f"{SLUG}: pack directory missing")
        if not PACK_DIR.is_dir():
            return
        files = pack_text_files()
        self.assertTrue(files, f"{SLUG}: no text files found under pack")
        present = {p.relative_to(PACK_DIR).as_posix() for p in files}
        for expected in EXPECTED_PACK_FILES:
            self.assertIn(expected, present, f"{SLUG}: expected pack file missing: {expected}")
        checked = 0
        for path in files:
            with self.subTest(file=path.relative_to(PACK_DIR).as_posix()):
                checked += 1
                raw = path.read_bytes()
                rel = path.relative_to(PACK_DIR)
                self.assertNotIn(EM_DASH_BYTES, raw, f"{SLUG}: {rel} contains U+2014 bytes")
                text = raw.decode("utf-8")
                self.assertNotIn(EM_DASH, text, f"{SLUG}: {rel} contains U+2014")
                for host_path in HOST_PATHS:
                    self.assertNotIn(
                        host_path,
                        text,
                        f"{SLUG}: {rel} contains host path {host_path!r}",
                    )
        self.assertGreater(checked, 0, f"{SLUG}: no text files checked in pack")

    def test_second_pass_layers_incoda_manifest_headings_no_placeholders(self):
        # Objective: layers 00-04, INCODA.md and manifest.json exist,
        # are non-empty, markdown files carry a markdown heading,
        # and contain no TODO, TBD or placeholder text. The manifest
        # is JSON (inspected schema), so it must parse as an object
        # rather than carry a heading. Pack discovery is dynamic via
        # discover_manifest_slugs; no total pack count is hardcoded.
        self.assertIn(SLUG, discover_manifest_slugs())
        paths = [PACK_DIR / "layers" / name for name in REQUIRED_LAYERS]
        paths.append(PACK_DIR / "INCODA.md")
        paths.append(PACK_DIR / "manifest.json")
        prohibition_re = re.compile(
            r"(?:no|never|without)\b[^.:\n]{0,90}placeholder[^.:\n]{0,40}",
            re.IGNORECASE,
        )
        forbidden_res = (
            re.compile(r"\bTODO\b", re.IGNORECASE),
            re.compile(r"\bTBD\b", re.IGNORECASE),
            re.compile(r"lorem\s+ipsum", re.IGNORECASE),
            re.compile(r"\{\{[^}]+\}\}"),
            re.compile(r"\[placeholder\]|<placeholder[^>]*>", re.IGNORECASE),
        )
        for path in paths:
            rel = path.relative_to(ROOT).as_posix()
            with self.subTest(file=rel):
                self.assertTrue(path.is_file(), f"missing {rel}")
                raw = path.read_bytes()
                self.assertGreater(len(raw), 0, f"{rel} is empty")
                text = raw.decode("utf-8")
                self.assertTrue(text.strip(), f"{rel} is blank")
                for pattern in forbidden_res:
                    self.assertIsNone(
                        pattern.search(text),
                        f"{rel}: forbidden placeholder marker {pattern.pattern!r}",
                    )
                # A prohibition sentence that bans placeholder text is
                # not itself placeholder content; strip only clauses
                # of the form no/never/without ... placeholder ...
                # then the bare word must not remain anywhere.
                cleaned = prohibition_re.sub(" ", text)
                self.assertNotIn(
                    "placeholder", cleaned.lower(), f"{rel}: placeholder text present"
                )
                self.assertNotIn("lorem ipsum", cleaned.lower(), f"{rel}: lorem ipsum present")
                if path.suffix == ".md":
                    self.assertTrue(
                        any(line.startswith("#") for line in text.splitlines()),
                        f"{rel}: no markdown heading found",
                    )
                else:
                    parsed = json.loads(text)
                    self.assertIsInstance(parsed, dict, f"{rel}: manifest must be a JSON object")

    def test_second_pass_manifest_slug_and_catalog_slug_when_schema_lists_them(self):
        # Inspected schema (tools/incodafab.py validate_pack and the
        # live manifest.json / CATALOG.json): manifest carries a
        # "slug" field, and CATALOG.json carries "packs", a list of
        # entries each carrying "slug". Assert equality/encoding
        # only when those inspected fields are present. Packs are
        # discovered dynamically; no total pack count is hardcoded.
        manifest = load_manifest()
        if "slug" in manifest:
            self.assertEqual(manifest.get("slug"), SLUG)
            self.assertEqual(manifest.get("slug"), PACK_DIR.name)
        catalog_path = ROOT / "CATALOG.json"
        self.assertTrue(catalog_path.is_file(), "CATALOG.json missing at repo root")
        catalog = json.loads(catalog_path.read_bytes().decode("utf-8"))
        self.assertIsInstance(catalog, dict, "CATALOG.json must be a JSON object")
        packs = catalog.get("packs")
        if isinstance(packs, list) and any(
            isinstance(e, dict) and isinstance(e.get("slug"), str) for e in packs
        ):
            slugs = [
                e["slug"]
                for e in packs
                if isinstance(e, dict) and isinstance(e.get("slug"), str)
            ]
            self.assertIn(SLUG, slugs, f"{SLUG} not encoded in CATALOG.json slugs")
            self.assertEqual(len(slugs), len(set(slugs)), "duplicate slugs in CATALOG.json")
            self.assertEqual(set(slugs), set(discover_manifest_slugs()))
            self.assertEqual(catalog.get("pack_count"), len(slugs))

    def test_second_pass_bench_every_line_parses_with_inspected_keys(self):
        # Inspected validator (validate_pack) and sibling bench
        # format: every non-empty line of bench/dev.jsonl and
        # bench/unseen.jsonl is a JSON object with exactly the keys
        # id, prompt, oracle_kind, oracle_spec, oracle_kind must be
        # a supported oracle, and prompts must be non-empty strings.
        for bench_name in BENCH_FILES:
            with self.subTest(bench=bench_name):
                bench_path = PACK_DIR / "bench" / bench_name
                self.assertTrue(bench_path.is_file(), f"missing bench/{bench_name}")
                rows = load_bench_rows(bench_name)
                self.assertGreaterEqual(len(rows), MIN_TASKS_PER_FILE)
                raw_lines = [
                    ln
                    for ln in bench_path.read_text(encoding="utf-8").splitlines()
                    if ln.strip()
                ]
                self.assertEqual(len(rows), len(raw_lines))
                for lineno, task in rows:
                    with self.subTest(bench=bench_name, line=lineno):
                        self.assertIsInstance(task, dict, f"bench/{bench_name}:{lineno} not an object")
                        self.assertEqual(
                            set(task.keys()),
                            EXPECTED_BENCH_KEYS,
                            f"bench/{bench_name}:{lineno}: inspected bench keys mismatch",
                        )
                        self.assertIsInstance(task.get("id"), str)
                        self.assertTrue(str(task["id"]).strip())
                        self.assertIsInstance(task.get("prompt"), str)
                        self.assertTrue(str(task["prompt"]).strip())
                        self.assertIn(task.get("oracle_kind"), SUPPORTED_ORACLES)
                        self.assertIsInstance(task.get("oracle_spec"), dict)

    def test_second_pass_derived_layer_heading_terms_appear_in_incoda(self):
        # At least three domain terms derived dynamically from the
        # existing layer headings must appear in compiled INCODA.md.
        # Terms are extracted from heading lines at runtime, not
        # hardcoded phrases, so this binds layers to INCODA.md.
        incoda_text = (PACK_DIR / "INCODA.md").read_text(encoding="utf-8")
        incoda_low = incoda_text.lower()
        stop = {
            "layer", "and", "the", "with", "from", "into", "zero", "trust",
            "security", "hardening", "incoda", "skills", "rules", "persona",
        }
        candidates = []
        for name in REQUIRED_LAYERS:
            layer_text = (PACK_DIR / "layers" / name).read_text(encoding="utf-8")
            headings = [ln for ln in layer_text.splitlines() if ln.startswith("#")]
            self.assertTrue(headings, f"layers/{name}: no heading lines derived")
            for heading in headings:
                cleaned = heading.lstrip("#").strip()
                cleaned = re.sub(r"\(.*?\)", " ", cleaned)
                cleaned = cleaned.split(":", 1)[-1] if ":" in cleaned else cleaned
                tokens = re.findall(r"[A-Za-z][A-Za-z0-9/-]+", cleaned)
                words = [t for t in tokens if t.lower() not in stop and len(t) >= 4]
                candidates.extend(words)
                candidates.extend(f"{a} {b}" for a, b in zip(words, words[1:]))
        candidates = list(dict.fromkeys(candidates))
        self.assertGreaterEqual(
            len(candidates), 3, f"too few heading terms derived: {candidates[:10]!r}"
        )
        found = [c for c in candidates if c in incoda_text or c.lower() in incoda_low]
        self.assertGreaterEqual(
            len(found),
            3,
            f"fewer than three derived layer heading terms in INCODA.md; "
            f"found={found!r} candidates={candidates[:10]!r}",
        )

    def test_second_pass_chr8212_nowhere_in_pack_bench_manifest_or_this_file(self):
        # chr(8212) is U+2014 EM DASH. It must appear nowhere in pack
        # text, bench files, manifest.json, CATALOG.json, or this
        # test file itself (checked via its own bytes through
        # __file__, hermetic root via parents[1]).
        em = chr(8212)
        self.assertEqual(em, EM_DASH)
        this_file = pathlib.Path(__file__).resolve()
        self.assertEqual(this_file.parent.parent, ROOT)
        self.assertNotIn(em.encode("utf-8"), this_file.read_bytes(), "chr(8212) in this test file")
        self.assertNotIn(em, this_file.read_text(encoding="utf-8"))
        catalog_path = ROOT / "CATALOG.json"
        self.assertTrue(catalog_path.is_file(), "CATALOG.json missing")
        self.assertNotIn(em.encode("utf-8"), catalog_path.read_bytes(), "chr(8212) in CATALOG.json")
        files = pack_text_files()
        self.assertTrue(files, "no pack text files discovered")
        present = {p.relative_to(PACK_DIR).as_posix() for p in files}
        for expected in EXPECTED_PACK_FILES:
            self.assertIn(expected, present, f"expected pack file missing: {expected}")
        for path in files:
            rel = path.relative_to(PACK_DIR).as_posix()
            with self.subTest(file=rel):
                raw = path.read_bytes()
                self.assertNotIn(em.encode("utf-8"), raw, f"{rel}: chr(8212) bytes present")
                self.assertNotIn(em, raw.decode("utf-8"), f"{rel}: chr(8212) present")


if __name__ == "__main__":
    unittest.main()
