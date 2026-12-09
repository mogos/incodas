"""Hermetic contract tests for the postgres-clickhouse-ops pack.

Resolves the repo root from this file's location via
Path(__file__).resolve().parents[1], derives the pack slug from the
postgres-clickhouse-ops directory name, and checks only that pack:
manifest slug/tier and key contract, all five layers, compiled
INCODA.md byte-for-byte against the validator recompile logic in
tools/incodafab.py, manifest hashes and token estimate against the
compiled bytes, both bench splits as JSONL with unique ids and
disjoint splits, the dynamic pack discovery on disk and its
CATALOG.json entry, and no U+2014 em dash or host path in pack text.
No global pack count is asserted, and no network or subprocess is used.
Slug-specific assertions are derived from the actual layer and bench
content on disk (python_exec bench oracles, dev-/unseen- id prefixes,
Postgres and ClickHouse coverage in every layer, and the compile
command named in layer 03).
Second-pass hardening additionally proves: layers 00-04, INCODA.md and
manifest.json exist, are non-empty, carry markdown headings (JSON for
the manifest) and contain no stub markers; manifest slug, status and
tier agree with the single CATALOG.json entry for this slug when those
fields are present; every non-empty bench line parses as JSON with the
inspected required keys; at least three domain terms derived from the
layer 02 headings appear in the compiled INCODA.md; and the U+2014
character (code point 8212) appears nowhere in pack text, bench,
manifest, or this test file.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
import unicodedata
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PACK_DIR = ROOT / "postgres-clickhouse-ops"
SLUG = PACK_DIR.name

EXPECTED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)

BENCH_SPLITS = ("dev", "unseen")

EM_DASH = chr(0x2014)
EM_DASH_BYTES = EM_DASH.encode("utf-8")
HOST_PATH_MARKERS = ("/data/", "/home/", "/root/", "/Users/")

# Mirrors TIER_CEILINGS and SUPPORTED_ORACLES in tools/incodafab.py.
TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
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

# Keys present in the actual postgres-clickhouse-ops manifest.json.
REQUIRED_MANIFEST_KEYS = frozenset(
    {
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
    }
)

HEX64_RE = re.compile(r"[0-9a-f]{64}")


def load_manifest() -> dict:
    return json.loads((PACK_DIR / "manifest.json").read_text(encoding="utf-8"))


def pack_text_files() -> list[pathlib.Path]:
    return sorted(
        p
        for p in PACK_DIR.rglob("*")
        if p.is_file() and p.suffix in {".md", ".json", ".jsonl"}
    )


def est_tokens(text: str) -> int:
    # Mirrors est_tokens in tools/incodafab.py.
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def compile_layers_bytes(manifest: dict) -> bytes:
    # Mirrors compile_layers_bytes in tools/incodafab.py.
    layers_dir = PACK_DIR / "layers"
    layer_files = sorted(
        (p for p in layers_dir.glob("*.md") if p.is_file()),
        key=lambda p: (p.name, str(p)),
    )
    ver = str(manifest.get("version") or "2.0.0")
    tier = str(manifest.get("tier") or "full")
    parts = [
        f"[INCODA-PREFIX: {SLUG} | v{ver} | tier={tier} | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
    ]
    for layer_file in layer_files:
        txt = unicodedata.normalize(
            "NFC", layer_file.read_text(encoding="utf-8").replace("\r\n", "\n")
        ).strip()
        parts.append(f"\n<!-- LAYER: {layer_file.name} -->\n{txt}")
    parts.append("\n[INCODA-END]")
    return ("\n".join(parts).rstrip("\n") + "\n").encode("utf-8")


def load_bench_rows(split: str) -> list[dict]:
    path = PACK_DIR / "bench" / f"{split}.jsonl"
    rows: list[dict] = []
    for lineno, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise AssertionError(
                f"{split}.jsonl line {lineno} is not valid JSON: {exc}"
            ) from exc
        if not isinstance(row, dict):
            raise AssertionError(f"{split}.jsonl line {lineno} must be an object")
        rows.append(row)
    return rows


class TestPostgresClickhouseOpsPack(unittest.TestCase):
    def test_pack_directory_exists(self) -> None:
        self.assertTrue(PACK_DIR.is_dir(), f"pack directory missing: {SLUG}")
        self.assertEqual(PACK_DIR.name, SLUG)
        self.assertEqual(SLUG, "postgres-clickhouse-ops")
        self.assertEqual(PACK_DIR.resolve().parent, ROOT.resolve())
        for rel in ("manifest.json", "INCODA.md", "layers", "bench"):
            self.assertTrue((PACK_DIR / rel).exists(), f"missing {rel}")

    def test_manifest_parses_and_matches_pack_directory(self) -> None:
        manifest_path = PACK_DIR / "manifest.json"
        self.assertTrue(manifest_path.is_file(), "manifest.json is missing")
        raw = manifest_path.read_bytes()
        self.assertGreater(len(raw), 0, "manifest.json is empty")
        self.assertNotIn(EM_DASH_BYTES, raw)
        manifest = load_manifest()
        self.assertIsInstance(manifest, dict)
        self.assertEqual(manifest.get("slug"), SLUG)
        self.assertEqual(manifest.get("slug"), PACK_DIR.name)
        self.assertEqual(manifest.get("schema"), "mogos.incoda/2.1")
        # Actual values in the postgres-clickhouse-ops manifest on disk.
        self.assertEqual(manifest.get("tier"), "standard")
        self.assertEqual(manifest.get("domain"), "postgres_clickhouse_ops")
        self.assertEqual(manifest.get("oracle_kind"), "json_schema")
        self.assertEqual(manifest.get("visibility"), "open_cleanroom")
        self.assertEqual(manifest.get("license"), "Apache-2.0")
        self.assertIn(manifest.get("tier"), TIER_CEILINGS)
        for key in ("id", "title", "version"):
            self.assertIsInstance(manifest.get(key), str, key)
            self.assertTrue(manifest[key].strip(), key)

    def test_manifest_actual_key_contract(self) -> None:
        manifest = load_manifest()
        missing = REQUIRED_MANIFEST_KEYS - set(manifest.keys())
        self.assertEqual(missing, set(), f"missing manifest keys: {sorted(missing)}")
        # bool is never an int for integer fields (type(x) is int).
        self.assertIs(type(manifest.get("token_budget")), int)
        self.assertGreater(manifest["token_budget"], 0)
        self.assertLessEqual(
            manifest["token_budget"], TIER_CEILINGS[manifest["tier"]]
        )
        self.assertIs(type(manifest.get("actual_tokens_est")), int)
        self.assertGreater(manifest["actual_tokens_est"], 0)
        self.assertLessEqual(
            manifest["actual_tokens_est"],
            min(manifest["token_budget"], TIER_CEILINGS[manifest["tier"]]),
        )
        self.assertIsInstance(manifest.get("target_models"), list)
        self.assertTrue(manifest["target_models"])
        self.assertTrue(
            all(
                isinstance(item, str) and item.strip()
                for item in manifest["target_models"]
            )
        )
        self.assertIsInstance(manifest.get("used_by"), list)
        self.assertIsInstance(manifest.get("metrics"), dict)
        for field in ("byte0_sha256", "layers_sha256"):
            self.assertIsInstance(manifest.get(field), str, field)
            self.assertIsNotNone(HEX64_RE.fullmatch(manifest[field]), field)

    def test_five_layers_exist_and_are_non_empty(self) -> None:
        layers_dir = PACK_DIR / "layers"
        self.assertTrue(layers_dir.is_dir(), "layers directory is missing")
        present = sorted(p.name for p in layers_dir.glob("*.md") if p.is_file())
        self.assertEqual(
            present,
            sorted(EXPECTED_LAYERS),
            "layers/ must contain exactly the five required layers in order",
        )
        for index, name in enumerate(EXPECTED_LAYERS):
            with self.subTest(layer=name):
                layer = layers_dir / name
                self.assertTrue(layer.is_file(), f"missing layer: {name}")
                raw = layer.read_bytes()
                self.assertGreater(len(raw), 0, f"layer is empty: {name}")
                self.assertNotIn(EM_DASH_BYTES, raw, f"U+2014 in {name}")
                text = raw.decode("utf-8")
                self.assertTrue(text.strip(), f"layer is empty: {name}")
                # Derived heading order: Layer 0 through Layer 4 in file order.
                first_line = text.strip().splitlines()[0]
                self.assertTrue(
                    first_line.startswith(f"# Layer {index}:"),
                    f"{name} heading out of order: {first_line!r}",
                )
                # Slug-specific coverage derived from the actual layers:
                # every layer addresses both engines.
                self.assertIn("Postgres", text, name)
                self.assertIn("ClickHouse", text, name)

    def test_layer_content_derived_from_actual_pack(self) -> None:
        def layer_text(name: str) -> str:
            return (PACK_DIR / "layers" / name).read_text(encoding="utf-8")

        self.assertIn("EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)", layer_text("01-rules.md"))
        self.assertIn("PgBouncer", layer_text("01-rules.md"))
        self.assertIn("pg_stat_statements", layer_text("02-skills.md"))
        self.assertIn("system.query_log", layer_text("02-skills.md"))
        self.assertIn(
            f"python3 tools/incodafab.py pack --slug {SLUG}",
            layer_text("03-tools-scripts.md"),
        )
        self.assertIn(
            "python3 -m unittest discover -s tests -p test_postgres_clickhouse_ops_pack.py",
            layer_text("03-tools-scripts.md"),
        )
        self.assertIn("CREATE INDEX CONCURRENTLY", layer_text("04-exemplars.md"))

    def test_compiled_incoda_matches_validator_recompile(self) -> None:
        incoda = PACK_DIR / "INCODA.md"
        self.assertTrue(incoda.is_file(), "INCODA.md is missing")
        raw = incoda.read_bytes()
        self.assertGreater(len(raw), 0, "INCODA.md is empty")
        self.assertNotIn(EM_DASH_BYTES, raw)
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "BOM forbidden")
        self.assertNotIn(b"\r", raw, "CR forbidden, LF only")
        self.assertTrue(raw.endswith(b"\n"), "must end with a trailing LF")
        self.assertFalse(raw.endswith(b"\n\n"), "exactly one trailing LF")
        text = raw.decode("utf-8")
        self.assertTrue(text.strip(), "INCODA.md is empty")
        self.assertEqual(unicodedata.normalize("NFC", text), text)
        manifest = load_manifest()
        expected_header = (
            f"[INCODA-PREFIX: {SLUG} | v{manifest.get('version')} | "
            f"tier={manifest.get('tier')} | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
        )
        lines = text.splitlines()
        self.assertEqual(lines[0], expected_header)
        self.assertEqual(lines[-1].strip(), "[INCODA-END]")
        for name in EXPECTED_LAYERS:
            self.assertIn(f"<!-- LAYER: {name} -->", text, name)
        # Byte-for-byte parity with the validator recompile (Skill: compiled
        # pack must equal compile_layers_bytes(layers/, manifest)).
        self.assertEqual(raw, compile_layers_bytes(manifest))

    def test_hashes_and_token_estimate_match_validator(self) -> None:
        manifest = load_manifest()
        raw = (PACK_DIR / "INCODA.md").read_bytes()
        text = raw.decode("utf-8")
        actual_sha = hashlib.sha256(raw).hexdigest()
        self.assertEqual(manifest.get("byte0_sha256"), actual_sha)
        recompiled = compile_layers_bytes(manifest)
        layers_sha = hashlib.sha256(recompiled).hexdigest()
        self.assertEqual(manifest.get("layers_sha256"), layers_sha)
        self.assertEqual(manifest.get("byte0_sha256"), manifest.get("layers_sha256"))
        tokens = est_tokens(text)
        self.assertEqual(manifest.get("actual_tokens_est"), tokens)
        tier = manifest["tier"]
        budget = manifest["token_budget"]
        self.assertLessEqual(budget, TIER_CEILINGS[tier])
        self.assertLessEqual(tokens, min(budget, TIER_CEILINGS[tier]))
        self.assertLessEqual(tokens, TIER_CEILINGS[tier])

    def test_bench_splits_are_non_empty_valid_jsonl_disjoint(self) -> None:
        incoda_lower = (PACK_DIR / "INCODA.md").read_text(encoding="utf-8").lower()
        ids_by_split: dict[str, list[str]] = {}
        for split in BENCH_SPLITS:
            with self.subTest(split=split):
                path = PACK_DIR / "bench" / f"{split}.jsonl"
                self.assertTrue(path.is_file(), f"missing bench split: {split}")
                raw = path.read_bytes()
                self.assertGreater(len(raw), 0, f"bench split is empty: {split}")
                self.assertNotIn(EM_DASH_BYTES, raw, f"U+2014 in {split}.jsonl")
                rows = load_bench_rows(split)
                # Validator requires at least two tasks per split.
                self.assertGreaterEqual(len(rows), 2, f"{split}.jsonl rows")
                ids: list[str] = []
                for row in rows:
                    for key in ("id", "prompt", "oracle_kind", "oracle_spec"):
                        self.assertIn(key, row, f"{split} row missing key {key}")
                    self.assertIsInstance(row["id"], str)
                    self.assertTrue(row["id"].strip())
                    # Actual id prefixes on disk: dev-01..., unseen-01...
                    self.assertTrue(
                        row["id"].startswith(f"{split}-"),
                        f"{split} id lacks {split}- prefix: {row['id']!r}",
                    )
                    self.assertIsInstance(row["prompt"], str)
                    self.assertTrue(row["prompt"].strip())
                    # Actual prompt shape on disk: "Write a Python module
                    # defining `<name>(...) -> ...` ... fenced `python` block."
                    self.assertIn("Write a Python module defining `", row["prompt"])
                    self.assertIn("Return ONLY a fenced `python` block.", row["prompt"])
                    # Actual bench oracle on disk is python_exec for every row
                    # (the manifest-level oracle_kind is json_schema).
                    self.assertEqual(row["oracle_kind"], "python_exec")
                    self.assertIn(row["oracle_kind"], SUPPORTED_ORACLES)
                    self.assertIsInstance(row["oracle_spec"], dict)
                    test_code = row["oracle_spec"].get("test_code")
                    self.assertIsInstance(test_code, str)
                    self.assertTrue(test_code.strip())
                    self.assertIn("assert", test_code)
                    if split == "unseen":
                        # Validator leakage scan: first 48 chars of the
                        # unseen prompt must not appear in INCODA.md.
                        prompt_key = row["prompt"].strip().lower()[:48]
                        self.assertGreaterEqual(len(prompt_key), 48)
                        self.assertNotIn(prompt_key, incoda_lower)
                    ids.append(row["id"])
                self.assertEqual(
                    len(ids), len(set(ids)), f"duplicate ids in {split}.jsonl"
                )
                ids_by_split[split] = ids
        self.assertTrue(
            set(ids_by_split["dev"]).isdisjoint(ids_by_split["unseen"]),
            "dev and unseen bench ids must be disjoint",
        )

    def test_dynamic_pack_discovery_and_catalog_entry(self) -> None:
        # Dynamic discovery: slugs come from manifest.json files on disk
        # directly under ROOT, never a hardcoded total pack count and
        # never the current working directory.
        discovered = sorted(
            p.parent.name
            for p in ROOT.glob("*/manifest.json")
            if p.is_file()
        )
        self.assertIn(SLUG, discovered)
        self.assertEqual(discovered, sorted(discovered))
        self.assertEqual(len(discovered), len(set(discovered)))
        # CATALOG.json (at the hermetic ROOT, not the CWD) must list this
        # pack exactly once, with fields consistent with the manifest
        # and with the on-disk bench rows. The catalog total is checked
        # against dynamic discovery, not a pinned number.
        catalog_path = ROOT / "CATALOG.json"
        self.assertTrue(catalog_path.is_file(), "CATALOG.json is missing")
        catalog_raw = catalog_path.read_bytes()
        self.assertGreater(len(catalog_raw), 0, "CATALOG.json is empty")
        self.assertNotIn(EM_DASH_BYTES, catalog_raw)
        catalog = json.loads(catalog_raw.decode("utf-8"))
        self.assertIsInstance(catalog, dict)
        packs = catalog.get("packs")
        self.assertIsInstance(packs, list)
        self.assertTrue(packs)
        catalog_slugs = [entry.get("slug") for entry in packs]
        self.assertTrue(all(isinstance(s, str) and s for s in catalog_slugs))
        self.assertEqual(catalog_slugs, sorted(catalog_slugs))
        self.assertEqual(len(catalog_slugs), len(set(catalog_slugs)))
        self.assertEqual(set(catalog_slugs), set(discovered))
        if "pack_count" in catalog:
            self.assertIs(type(catalog["pack_count"]), int)
            self.assertEqual(catalog["pack_count"], len(packs))
            self.assertEqual(catalog["pack_count"], len(discovered))
        hits = [entry for entry in packs if entry.get("slug") == SLUG]
        self.assertEqual(len(hits), 1, "CATALOG.json must contain this pack once")
        entry = hits[0]
        manifest = load_manifest()
        for key in (
            "title",
            "version",
            "schema",
            "tier",
            "domain",
            "oracle_kind",
            "byte0_sha256",
            "status",
        ):
            self.assertEqual(entry.get(key), manifest.get(key), key)
        self.assertIs(entry.get("has_layers"), True)
        self.assertEqual(entry.get("tokens_est"), manifest.get("actual_tokens_est"))
        self.assertIs(type(entry.get("tokens_est")), int)
        self.assertEqual(entry.get("used_by"), manifest.get("used_by"))
        for split in BENCH_SPLITS:
            rows = load_bench_rows(split)
            self.assertEqual(entry.get(f"{split}_tasks"), len(rows), split)
            self.assertGreaterEqual(len(rows), 2, split)

    def test_second_pass_required_artifacts_headings_no_stub_markers(self) -> None:
        # Layers 00-04, INCODA.md and manifest.json must exist and be
        # non-empty. Markdown files must carry a markdown heading;
        # manifest.json instead must parse as a JSON object (it has no
        # markdown headings in the inspected schema).
        targets = [PACK_DIR / "layers" / name for name in EXPECTED_LAYERS]
        targets.append(PACK_DIR / "INCODA.md")
        for path in targets:
            with self.subTest(path=path.name):
                self.assertTrue(path.is_file(), f"missing required artifact: {path}")
                raw = path.read_bytes()
                self.assertGreater(len(raw), 0, f"empty required artifact: {path}")
                self.assertNotIn(EM_DASH_BYTES, raw, f"em dash bytes in {path.name}")
                text = raw.decode("utf-8")
                self.assertTrue(text.strip(), f"blank required artifact: {path}")
                lines = text.splitlines()
                if path.name == "INCODA.md":
                    # First heading-bearing text line is after the prefix.
                    self.assertTrue(
                        any(line.startswith("#") for line in lines),
                        "INCODA.md has no markdown heading",
                    )
                else:
                    self.assertTrue(
                        lines and lines[0].startswith("#"),
                        f"{path.name} first line is not a markdown heading",
                    )
                # No stub markers in the word-boundary sense used by the
                # validator slop scan in tools/incodafab.py. The literal
                # word for placeholder prose is not banned bare here:
                # layer 03 legitimately says "or placeholder text" when
                # describing the scan itself, so stub detection is the
                # whole-word TODO/TBD and Lorem ipsum forms instead.
                lowered = text.lower()
                for stub in ("todo", "tbd", "lorem ipsum"):
                    self.assertIsNone(
                        re.search(rf"\b{re.escape(stub)}\b", lowered),
                        f"stub marker {stub!r} in {path.name}",
                    )
        manifest_path = PACK_DIR / "manifest.json"
        self.assertTrue(manifest_path.is_file(), "manifest.json is missing")
        manifest_raw = manifest_path.read_bytes()
        self.assertGreater(len(manifest_raw), 0, "manifest.json is empty")
        self.assertNotIn(EM_DASH_BYTES, manifest_raw)
        manifest_text = manifest_raw.decode("utf-8")
        self.assertTrue(manifest_text.strip(), "manifest.json is blank")
        manifest = json.loads(manifest_text)
        self.assertIsInstance(manifest, dict)
        self.assertTrue(manifest, "manifest.json parses to an empty object")

    def test_second_pass_manifest_slug_status_tier_match_catalog(self) -> None:
        # Manifest slug must equal the pack slug under the inspected
        # schema. Any status/tier field present must be a non-empty
        # string and consistent with the CATALOG.json entry for that
        # slug under the inspected catalog schema (fields: slug, tier,
        # status, plus title/version/schema/domain/oracle_kind/
        # byte0_sha256/tokens_est/used_by/dev_tasks/unseen_tasks).
        manifest = load_manifest()
        self.assertEqual(manifest.get("slug"), "postgres-clickhouse-ops")
        self.assertEqual(manifest.get("slug"), SLUG)
        catalog = json.loads((ROOT / "CATALOG.json").read_text(encoding="utf-8"))
        self.assertIsInstance(catalog, dict)
        packs = catalog.get("packs")
        self.assertIsInstance(packs, list)
        self.assertTrue(packs, "CATALOG.json packs list is empty")
        hits = [entry for entry in packs if isinstance(entry, dict) and entry.get("slug") == SLUG]
        self.assertEqual(len(hits), 1, "CATALOG.json must contain this slug exactly once")
        entry = hits[0]
        self.assertEqual(entry.get("slug"), manifest.get("slug"))
        for field in ("status", "tier"):
            with self.subTest(field=field):
                if field not in manifest:
                    continue
                value = manifest[field]
                self.assertIsInstance(value, str, f"manifest {field} must be a string")
                self.assertTrue(value.strip(), f"manifest {field} must be non-empty")
                if field in entry:
                    self.assertIsInstance(entry[field], str, f"catalog {field} must be a string")
                    self.assertTrue(entry[field].strip(), f"catalog {field} must be non-empty")
                    self.assertEqual(entry[field], value, f"catalog {field} differs from manifest")

    def test_second_pass_bench_every_nonempty_line_required_keys(self) -> None:
        # Inspected bench schema on disk: every row is a JSON object
        # carrying id, prompt, oracle_kind and oracle_spec, where
        # oracle_spec carries test_code. No fields beyond those
        # actually present are invented here.
        for split in BENCH_SPLITS:
            with self.subTest(split=split):
                path = PACK_DIR / "bench" / f"{split}.jsonl"
                self.assertTrue(path.is_file(), f"missing bench/{split}.jsonl")
                raw_lines = path.read_text(encoding="utf-8").splitlines()
                nonempty = [line for line in raw_lines if line.strip()]
                self.assertTrue(nonempty, f"bench/{split}.jsonl has no non-empty lines")
                for lineno, line in enumerate(raw_lines, start=1):
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError as exc:
                        self.fail(f"bench/{split}.jsonl line {lineno} is not JSON: {exc}")
                    self.assertIsInstance(row, dict, f"bench/{split}.jsonl line {lineno} must be an object")
                    for key in ("id", "prompt", "oracle_kind", "oracle_spec"):
                        self.assertIn(key, row, f"bench/{split}.jsonl line {lineno} missing {key}")
                    self.assertIsInstance(row["id"], str)
                    self.assertTrue(row["id"].strip())
                    self.assertIsInstance(row["prompt"], str)
                    self.assertTrue(row["prompt"].strip())
                    self.assertIsInstance(row["oracle_kind"], str)
                    self.assertTrue(row["oracle_kind"].strip())
                    self.assertIn(row["oracle_kind"], SUPPORTED_ORACLES)
                    self.assertIsInstance(row["oracle_spec"], dict)
                    self.assertIn("test_code", row["oracle_spec"])
                    self.assertIsInstance(row["oracle_spec"]["test_code"], str)
                    self.assertTrue(row["oracle_spec"]["test_code"].strip())

    def test_second_pass_domain_terms_from_layer02_in_incoda(self) -> None:
        # Derive domain terms dynamically from layer 02 headings (and
        # their backticked identifiers) rather than pinning a fixed
        # vocabulary, then prove at least three appear in INCODA.md.
        layer02 = (PACK_DIR / "layers" / "02-skills.md").read_text(encoding="utf-8")
        headings = [line for line in layer02.splitlines() if line.startswith("#")]
        self.assertGreaterEqual(len(headings), 2, "layer 02 must carry multiple headings")
        terms: set[str] = set()
        stop = {
            "procedure", "workflow", "analysis", "triage", "diagnosis", "runbook",
            "checks", "check", "either", "engine", "engines", "first", "task",
            "route", "the", "to", "and", "or", "a", "an", "both", "safe",
            "slow", "connection", "capacity",
        }
        for heading in headings:
            for token in re.findall(r"[A-Za-z][A-Za-z0-9_.]+", heading):
                cleaned = token.strip("._").lower()
                if len(cleaned) >= 4 and cleaned not in stop and "_" not in cleaned[:1]:
                    terms.add(cleaned)
            for token in re.findall(r"`([^`]+)`", heading):
                term = token.strip().lower()
                if term:
                    terms.add(term)
        # Also harvest backticked identifiers from the layer 02 body
        # under those headings (for example pg_stat_statements).
        for token in re.findall(r"`([A-Za-z][A-Za-z0-9_.]+)`", layer02):
            terms.add(token.strip().lower())
        self.assertTrue(terms, "no domain terms derived from layer 02 headings")
        incoda_lower = (PACK_DIR / "INCODA.md").read_text(encoding="utf-8").lower()
        found = sorted(term for term in terms if term.lower() in incoda_lower)
        self.assertGreaterEqual(
            len(found), 3,
            f"fewer than three layer-02 domain terms in INCODA.md; found={found!r}",
        )

    def test_second_pass_no_em_dash_anywhere_including_this_file(self) -> None:
        self.assertEqual(chr(8212), chr(0x2014))
        # Pack text, bench and manifest.
        files = pack_text_files()
        self.assertTrue(files, "no pack text files found in second-pass sweep")
        for path in files:
            with self.subTest(path=path.relative_to(PACK_DIR).as_posix()):
                raw = path.read_bytes()
                self.assertNotIn(chr(8212).encode("utf-8"), raw)
                self.assertNotIn(chr(8212), raw.decode("utf-8"))
        manifest_raw = (PACK_DIR / "manifest.json").read_bytes()
        self.assertNotIn(chr(8212).encode("utf-8"), manifest_raw)
        # This test file itself (read via Path(__file__)) must not
        # contain the literal character; it references it only via
        # chr(8212) / chr(0x2014) so the sweep stays honest.
        self_path = pathlib.Path(__file__).resolve()
        self.assertEqual(self_path.name, "test_postgres_clickhouse_ops_pack.py")
        self_bytes = self_path.read_bytes()
        self.assertNotIn(chr(8212).encode("utf-8"), self_bytes)
        self.assertNotIn(chr(8212), self_bytes.decode("utf-8"))

    def test_no_em_dash_or_host_paths_in_pack_text(self) -> None:
        files = pack_text_files()
        self.assertTrue(files, "no pack text files found")
        # Sanity: the sweep must cover the contract files, not vacuously pass.
        covered = {p.relative_to(PACK_DIR).as_posix() for p in files}
        self.assertIn("manifest.json", covered)
        self.assertIn("INCODA.md", covered)
        self.assertIn("bench/dev.jsonl", covered)
        self.assertIn("bench/unseen.jsonl", covered)
        for name in EXPECTED_LAYERS:
            self.assertIn(f"layers/{name}", covered)
        for path in files:
            raw = path.read_bytes()
            rel = path.relative_to(PACK_DIR).as_posix()
            self.assertNotIn(
                EM_DASH_BYTES, raw, f"U+2014 em dash bytes found in {rel}"
            )
            text = raw.decode("utf-8")
            self.assertNotIn(EM_DASH, text, f"U+2014 em dash found in {rel}")
            self.assertNotIn(chr(0x2014), text, rel)
            for marker in HOST_PATH_MARKERS:
                self.assertNotIn(marker, text, f"host path marker {marker!r} in {rel}")


if __name__ == "__main__":
    unittest.main()
