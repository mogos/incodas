"""Contract tests for the systems-performance-profiling pack.

Hermetic, stdlib-only unittest suite. The repo root is resolved from
this file's location via parents[1] (tests/ is one level below the
root), so the suite passes from any working directory and needs no
network. The pack directory is derived from SLUG under that root.

Assertions mirror the live pack and the validator in
tools/incodafab.py: manifest slug and tier, the exact manifest key
set of schema mogos.incoda/2.1 at tier standard, five layer files
compiled into INCODA.md in order, byte-exact recompile parity with
compile_layers_bytes, byte0/layers SHA-256 over the compiled
INCODA.md bytes, estimated tokens as (utf8_len + 3) // 4 within the
tier ceiling, and bench records carrying exactly the keys id, prompt,
oracle_kind, oracle_spec with unique ids that are disjoint across
the dev and unseen splits, dynamic pack discovery from the repo
root (compared against CATALOG.json with no hardcoded pack count),
and a CATALOG.json entry matching the live manifest and bench
counts. No pack-count total is hardcoded anywhere
in this file. Slug-specific expectations (title prefix, domain,
required_keys appearing in each prompt) are derived from the actual
manifest, layer, and bench content on disk.
"""

import hashlib
import json
import pathlib
import re
import unicodedata
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SLUG = "systems-performance-profiling"
PACK_DIR = ROOT / SLUG

EM_DASH = chr(0x2014)
EM_DASH_BYTES = EM_DASH.encode("utf-8")
HOST_PATH_MARKERS = ("/data/", "/home/", "/root/", "/Users/")
TEXT_SUFFIXES = {".md", ".json", ".jsonl"}

# Mirrors TIER_CEILINGS / TOKEN_CEILING in tools/incodafab.py.
TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
GLOBAL_TOKEN_CEILING = 15000

EXPECTED_MANIFEST_KEYS = {
    "actual_tokens_est",
    "byte0_sha256",
    "domain",
    "id",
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
EXPECTED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)
BENCH_SPLITS = ("dev", "unseen")
EXPECTED_BENCH_KEYS = {"id", "prompt", "oracle_kind", "oracle_spec"}
# Validator minimum: bench/<split>.jsonl needs >= 2 tasks.
MIN_TASKS_PER_FILE = 2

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


def est_tokens(raw_bytes: bytes) -> int:
    # Mirrors est_tokens() in tools/incodafab.py: max(1, (utf8_len + 3) // 4).
    return max(1, (len(raw_bytes) + 3) // 4)


def sha256_hex(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()


def pack_text_files():
    if not PACK_DIR.is_dir():
        return []
    return sorted(
        path
        for path in PACK_DIR.rglob("*")
        if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES
    )


def compile_expected(manifest) -> bytes:
    """Byte-exact replica of compile_layers_bytes in tools/incodafab.py."""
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
    for layer_path in layer_files:
        txt = unicodedata.normalize(
            "NFC",
            layer_path.read_text(encoding="utf-8").replace("\r\n", "\n"),
        ).strip()
        parts.append(f"\n<!-- LAYER: {layer_path.name} -->\n{txt}")
    parts.append("\n[INCODA-END]")
    return ("\n".join(parts).rstrip("\n") + "\n").encode("utf-8")


def load_bench_records(split: str):
    path = PACK_DIR / "bench" / f"{split}.jsonl"
    text = path.read_text(encoding="utf-8")
    records = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        records.append((lineno, json.loads(line)))
    return records


class SystemsPerformanceProfilingPackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest_path = PACK_DIR / "manifest.json"
        cls.incoda_path = PACK_DIR / "INCODA.md"

    def load_manifest(self):
        self.assertTrue(
            self.manifest_path.is_file(),
            f"manifest missing: {SLUG}/manifest.json",
        )
        raw = self.manifest_path.read_bytes()
        self.assertTrue(raw.strip(), "manifest.json is empty")
        self.assertNotIn(EM_DASH_BYTES, raw)
        manifest = json.loads(raw.decode("utf-8"))
        self.assertIsInstance(manifest, dict)
        return manifest

    def test_pack_directory_exists(self):
        self.assertTrue(PACK_DIR.is_dir(), f"pack directory missing: {SLUG}")
        self.assertEqual(PACK_DIR.name, SLUG)
        # Root is derived hermetically from this test file, not the cwd.
        self.assertEqual(ROOT, pathlib.Path(__file__).resolve().parents[1])
        self.assertEqual(PACK_DIR.parent, ROOT)
        for rel in ("layers", "bench"):
            self.assertTrue((PACK_DIR / rel).is_dir(), f"{SLUG}/{rel} missing")

    def test_manifest_parses_and_matches_pack_directory(self):
        manifest = self.load_manifest()
        self.assertEqual(set(manifest.keys()), EXPECTED_MANIFEST_KEYS)
        self.assertEqual(manifest["slug"], SLUG)
        self.assertEqual(manifest["slug"], PACK_DIR.name)
        self.assertEqual(manifest["schema"], "mogos.incoda/2.1")
        self.assertEqual(manifest["version"], "2.1.0")
        self.assertEqual(manifest["tier"], "standard")
        self.assertIn(manifest["tier"], TIER_CEILINGS)
        self.assertEqual(manifest["domain"], "systems_performance_profiling")
        self.assertEqual(manifest["oracle_kind"], "json_schema")
        self.assertEqual(manifest["visibility"], "open_cleanroom")
        self.assertEqual(manifest["license"], "Apache-2.0")
        self.assertTrue(str(manifest["title"]).strip())
        self.assertTrue(
            manifest["title"].startswith("Systems Performance Profiling"),
            f"unexpected manifest title: {manifest['title']!r}",
        )
        # Title suffix is taken from the live manifest, not re-invented:
        # it must name the same subject the layers are about.
        self.assertIn("Percentile", manifest["title"])
        self.assertTrue(str(manifest["id"]).strip())
        self.assertIn(manifest["status"], {"candidate", "verified", "ceiling_needs_harder_bench", "promoted"})
        # bool is never accepted as an int (type(...) is int, in that order).
        self.assertIs(type(manifest["token_budget"]), int)
        self.assertEqual(manifest["token_budget"], 8000)
        self.assertIs(type(manifest["actual_tokens_est"]), int)
        self.assertGreater(manifest["actual_tokens_est"], 0)
        self.assertIsInstance(manifest["target_models"], list)
        self.assertTrue(manifest["target_models"])
        self.assertTrue(
            all(isinstance(m, str) and m.strip() for m in manifest["target_models"])
        )
        self.assertIsInstance(manifest["used_by"], list)
        self.assertTrue(manifest["used_by"])
        self.assertIsInstance(manifest["metrics"], dict)
        self.assertTrue(EXPECTED_METRIC_KEYS.issubset(set(manifest["metrics"].keys())))
        for field in ("byte0_sha256", "layers_sha256"):
            value = manifest[field]
            self.assertIsInstance(value, str)
            self.assertEqual(len(value), 64)
            self.assertTrue(
                all(c in "0123456789abcdef" for c in value),
                f"{field} is not lowercase hex sha256: {value!r}",
            )
        self.assertEqual(manifest["byte0_sha256"], manifest["layers_sha256"])

    def test_token_estimate_within_tier_ceiling(self):
        manifest = self.load_manifest()
        ceiling = TIER_CEILINGS[manifest["tier"]]
        self.assertLessEqual(manifest["token_budget"], ceiling)
        self.assertLessEqual(
            manifest["actual_tokens_est"],
            min(manifest["token_budget"], ceiling),
        )
        self.assertLessEqual(manifest["actual_tokens_est"], GLOBAL_TOKEN_CEILING)
        raw = self.incoda_path.read_bytes()
        self.assertEqual(manifest["actual_tokens_est"], est_tokens(raw))
        self.assertLessEqual(est_tokens(raw), ceiling)

    def test_five_layers_exist_and_are_non_empty(self):
        layers_dir = PACK_DIR / "layers"
        self.assertTrue(layers_dir.is_dir(), "layers/ directory missing")
        on_disk = tuple(
            sorted(
                p.name
                for p in layers_dir.glob("*.md")
                if p.is_file()
            )
        )
        self.assertEqual(on_disk, EXPECTED_LAYERS)
        for index, name in enumerate(EXPECTED_LAYERS):
            with self.subTest(layer=name):
                path = layers_dir / name
                self.assertTrue(path.is_file(), f"missing layers/{name}")
                raw = path.read_bytes()
                self.assertGreater(len(raw), 0, f"layers/{name} is empty")
                text = raw.decode("utf-8")
                self.assertTrue(text.strip(), f"layers/{name} is empty")
                self.assertNotIn(EM_DASH_BYTES, raw)
                # Actual layer heading convention: "# Layer <index>: ...".
                first_line = text.strip().splitlines()[0]
                self.assertTrue(
                    first_line.startswith(f"# Layer {index}:"),
                    f"layers/{name} heading mismatch: {first_line[:80]!r}",
                )

    def test_incoda_exists_non_empty_and_compiles_layers_in_order(self):
        manifest = self.load_manifest()
        self.assertTrue(self.incoda_path.is_file(), "INCODA.md missing")
        raw = self.incoda_path.read_bytes()
        self.assertGreater(len(raw), 0, "INCODA.md is empty")
        text = raw.decode("utf-8")
        self.assertTrue(text.strip())
        lines = text.splitlines()
        expected_header = (
            f"[INCODA-PREFIX: {SLUG} | v{manifest['version']} | "
            f"tier={manifest['tier']} | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
        )
        self.assertEqual(lines[0], expected_header)
        self.assertEqual(lines[-1].strip(), "[INCODA-END]")

        positions = []
        for name in EXPECTED_LAYERS:
            marker = f"<!-- LAYER: {name} -->"
            self.assertEqual(text.count(marker), 1, marker)
            idx = text.index(marker)
            body = (PACK_DIR / "layers" / name).read_text(
                encoding="utf-8"
            ).replace("\r\n", "\n").strip()
            self.assertTrue(body, f"layer {name} body is empty")
            body_idx = text.index(body, idx)
            positions.append((idx, body_idx))
        for (m1, c1), (m2, _c2) in zip(positions, positions[1:]):
            self.assertLess(m1, m2)
            self.assertLess(c1, m2)

    def test_compiled_pack_matches_validator_recompile(self):
        # Validator behaviour: INCODA.md must equal the canonical
        # compile_layers_bytes() recompile of layers/*.md byte for byte,
        # be LF-only with exactly one trailing LF, no BOM, NFC.
        manifest = self.load_manifest()
        raw = self.incoda_path.read_bytes()
        self.assertEqual(raw, compile_expected(manifest))
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM present")
        self.assertNotIn(b"\r", raw, "CR/CRLF present in INCODA.md")
        self.assertTrue(raw.endswith(b"\n"), "INCODA.md must end with LF")
        self.assertFalse(raw.endswith(b"\n\n"), "INCODA.md has blank final line")
        text = raw.decode("utf-8")
        self.assertEqual(unicodedata.normalize("NFC", text), text)

    def test_manifest_hashes_and_token_estimate_match_incoda(self):
        manifest = self.load_manifest()
        self.assertTrue(self.incoda_path.is_file(), "INCODA.md missing")
        raw = self.incoda_path.read_bytes()
        expected_hash = sha256_hex(raw)
        self.assertEqual(manifest["byte0_sha256"], expected_hash)
        self.assertEqual(manifest["layers_sha256"], expected_hash)
        self.assertEqual(manifest["layers_sha256"], sha256_hex(compile_expected(manifest)))
        self.assertEqual(manifest["actual_tokens_est"], est_tokens(raw))

    def test_bench_files_are_non_empty_valid_jsonl(self):
        manifest = self.load_manifest()
        for split in BENCH_SPLITS:
            with self.subTest(split=split):
                path = PACK_DIR / "bench" / f"{split}.jsonl"
                self.assertTrue(path.is_file(), f"missing bench/{split}.jsonl")
                raw = path.read_bytes()
                self.assertGreater(len(raw), 0, f"bench/{split}.jsonl is empty")
                self.assertNotIn(EM_DASH_BYTES, raw)
                text = raw.decode("utf-8")
                self.assertTrue(text.strip(), f"bench/{split}.jsonl is blank")

                records = []
                seen_ids = set()
                for lineno, line in enumerate(text.splitlines(), start=1):
                    if not line.strip():
                        continue
                    self.assertNotIn(
                        EM_DASH,
                        line,
                        f"bench/{split}.jsonl:{lineno}: U+2014 present",
                    )
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError as exc:
                        self.fail(f"bench/{split}.jsonl:{lineno}: invalid JSON: {exc}")
                    self.assertIsInstance(
                        record,
                        dict,
                        f"bench/{split}.jsonl:{lineno}: record is not an object",
                    )
                    self.assertEqual(
                        set(record.keys()),
                        EXPECTED_BENCH_KEYS,
                        f"bench/{split}.jsonl:{lineno}: unexpected keys",
                    )
                    rid = record["id"]
                    self.assertIsInstance(rid, str)
                    self.assertTrue(rid.strip())
                    self.assertNotIn(
                        rid, seen_ids, f"duplicate id {rid!r} in bench/{split}.jsonl"
                    )
                    seen_ids.add(rid)
                    prompt = record["prompt"]
                    self.assertIsInstance(prompt, str)
                    self.assertTrue(prompt.strip())
                    self.assertEqual(
                        record["oracle_kind"], manifest["oracle_kind"]
                    )
                    self.assertIsInstance(record["oracle_spec"], dict)
                    self.assertTrue(record["oracle_spec"])
                    required_keys = record["oracle_spec"].get("required_keys")
                    self.assertIsInstance(
                        required_keys,
                        list,
                        f"bench/{split}.jsonl:{lineno}: required_keys missing",
                    )
                    self.assertTrue(required_keys)
                    self.assertTrue(
                        all(
                            isinstance(k, str) and k.strip()
                            for k in required_keys
                        )
                    )
                    # Derived from actual bench content: every record's
                    # prompt names each required output key literally.
                    for key in required_keys:
                        self.assertIn(
                            key,
                            prompt,
                            f"bench/{split}.jsonl:{lineno}: prompt does not "
                            f"name required key {key!r}",
                        )
                    records.append(record)
                self.assertGreaterEqual(
                    len(records),
                    MIN_TASKS_PER_FILE,
                    f"bench/{split}.jsonl has too few tasks: {len(records)}",
                )
                self.assertEqual(len(records), len(seen_ids))

    def test_bench_splits_have_unique_disjoint_ids_and_prompts(self):
        by_split = {}
        for split in BENCH_SPLITS:
            records = [rec for _lineno, rec in load_bench_records(split)]
            self.assertGreaterEqual(len(records), MIN_TASKS_PER_FILE)
            by_split[split] = records
        ids_by_split = {
            split: [rec["id"] for rec in records]
            for split, records in by_split.items()
        }
        prompts_by_split = {
            split: [rec["prompt"] for rec in records]
            for split, records in by_split.items()
        }
        for split, ids in ids_by_split.items():
            self.assertEqual(
                len(ids), len(set(ids)), f"duplicate ids within bench/{split}.jsonl"
            )
            prompts = prompts_by_split[split]
            self.assertEqual(
                len(prompts),
                len(set(prompts)),
                f"duplicate prompts within bench/{split}.jsonl",
            )
        dev, unseen = BENCH_SPLITS
        self.assertTrue(
            set(ids_by_split[dev]).isdisjoint(ids_by_split[unseen]),
            "bench id shared across dev and unseen splits",
        )
        self.assertTrue(
            set(prompts_by_split[dev]).isdisjoint(prompts_by_split[unseen]),
            "bench prompt shared across dev and unseen splits",
        )

    def test_pack_discoverable_dynamically_from_repo_root(self):
        # Dynamic discovery: any top-level directory carrying a
        # manifest.json is a pack. No total count is pinned, so this
        # stays correct as packs are added. Hermetic: ROOT comes
        # from __file__, never from the process working directory.
        self.assertTrue(ROOT.is_dir())
        discovered = sorted(
            p.name
            for p in ROOT.iterdir()
            if p.is_dir() and (p / "manifest.json").is_file()
        )
        self.assertIn(SLUG, discovered)
        self.assertEqual(discovered, sorted(set(discovered)))
        # CATALOG.json pack list must mirror on-disk discovery exactly.
        catalog_path = ROOT / "CATALOG.json"
        self.assertTrue(catalog_path.is_file(), "CATALOG.json missing at root")
        catalog_raw = catalog_path.read_bytes()
        self.assertNotIn(EM_DASH_BYTES, catalog_raw)
        catalog = json.loads(catalog_raw.decode("utf-8"))
        self.assertIsInstance(catalog, dict)
        self.assertIn("packs", catalog)
        catalog_slugs = sorted(
            entry["slug"] for entry in catalog["packs"]
            if isinstance(entry, dict) and isinstance(entry.get("slug"), str)
        )
        self.assertEqual(catalog_slugs, discovered)
        self.assertEqual(len(catalog_slugs), len(set(catalog_slugs)))
        if type(catalog.get("pack_count")) is int:
            self.assertEqual(catalog["pack_count"], len(discovered))

    def test_catalog_entry_matches_manifest_and_bench(self):
        manifest = self.load_manifest()
        catalog_path = ROOT / "CATALOG.json"
        self.assertTrue(catalog_path.is_file(), "CATALOG.json missing at root")
        catalog = json.loads(catalog_path.read_bytes().decode("utf-8"))
        entries = [
            e for e in catalog.get("packs", [])
            if isinstance(e, dict) and e.get("slug") == SLUG
        ]
        self.assertEqual(len(entries), 1, f"expected exactly one CATALOG entry for {SLUG}")
        entry = entries[0]
        self.assertEqual(entry.get("title"), manifest["title"])
        self.assertEqual(entry.get("version"), manifest["version"])
        self.assertEqual(entry.get("schema"), manifest["schema"])
        self.assertEqual(entry.get("tier"), manifest["tier"])
        self.assertEqual(entry.get("domain"), manifest["domain"])
        self.assertEqual(entry.get("oracle_kind"), manifest["oracle_kind"])
        self.assertEqual(entry.get("status"), manifest["status"])
        self.assertEqual(entry.get("byte0_sha256"), manifest["byte0_sha256"])
        self.assertEqual(entry.get("tokens_est"), manifest["actual_tokens_est"])
        self.assertIs(entry.get("has_layers"), True)
        for split, field in (("dev", "dev_tasks"), ("unseen", "unseen_tasks")):
            with self.subTest(split=split):
                records = load_bench_records(split)
                self.assertGreaterEqual(len(records), MIN_TASKS_PER_FILE)
                if type(entry.get(field)) is int:
                    self.assertEqual(entry[field], len(records))

    def test_layers_incoda_manifest_exist_nonempty_with_headings_no_placeholders(self):
        # Objective: layers 00-04, INCODA.md and manifest.json exist,
        # are non-empty, carry markdown headings (where markdown),
        # and contain no unfinished-marker or placeholder text. Terms are
        # checked case-insensitively; the live pack has none.
        forbidden = ("todo", "tbd", "placeholder", "lorem ipsum")
        expected_paths = [PACK_DIR / "layers" / name for name in EXPECTED_LAYERS]
        expected_paths.append(self.incoda_path)
        expected_paths.append(self.manifest_path)
        for path in expected_paths:
            rel = path.relative_to(ROOT).as_posix()
            with self.subTest(file=rel):
                self.assertTrue(path.is_file(), f"missing {rel}")
                raw = path.read_bytes()
                self.assertGreater(len(raw), 0, f"{rel} is empty")
                text = raw.decode("utf-8")
                self.assertTrue(text.strip(), f"{rel} is blank")
                lowered = text.lower()
                for term in forbidden:
                    self.assertNotIn(term, lowered, f"{rel}: forbidden term {term!r}")
                if path.suffix == ".md":
                    self.assertTrue(
                        any(line.startswith("#") for line in text.splitlines()),
                        f"{rel}: no markdown heading found",
                    )
                # Manifest is JSON, so a heading is not expected there;
                # it must parse as an object instead (checked elsewhere).

    def test_manifest_slug_and_token_ceiling_from_readme(self):
        # Slug under the inspected schema (mogos.incoda/2.1): the
        # manifest field "slug" must equal the pack slug. If the
        # manifest carries an estimated-token field under that schema
        # (here actual_tokens_est), it must be a true int (not bool)
        # at or below the 15000 global ceiling stated in README.md.
        manifest = self.load_manifest()
        self.assertEqual(manifest.get("slug"), SLUG)
        readme_path = ROOT / "README.md"
        self.assertTrue(readme_path.is_file(), "README.md missing at root")
        readme_text = readme_path.read_text(encoding="utf-8")
        match = re.search(r"global ceiling of\s+(\d+)", readme_text)
        self.assertIsNotNone(match, "README.md does not state a global token ceiling")
        readme_ceiling = int(match.group(1))
        self.assertEqual(readme_ceiling, 15000)
        self.assertEqual(readme_ceiling, GLOBAL_TOKEN_CEILING)
        for field in ("actual_tokens_est", "token_budget"):
            if field in manifest:
                value = manifest[field]
                self.assertIs(
                    type(value), int, f"manifest {field} must be int, got {type(value).__name__}"
                )
                self.assertGreater(value, 0, f"manifest {field} must be positive")
                self.assertLessEqual(
                    value, readme_ceiling, f"manifest {field} exceeds README global ceiling"
                )

    def test_catalog_encodes_slug_if_schema_lists_slugs(self):
        # Inspected CATALOG.json schema: a dict with a "packs" list
        # whose entries carry "slug". Only assert encoding when that
        # inspected shape is present; never hardcode a pack count.
        catalog_path = ROOT / "CATALOG.json"
        self.assertTrue(catalog_path.is_file(), "CATALOG.json missing at root")
        catalog = json.loads(catalog_path.read_bytes().decode("utf-8"))
        self.assertIsInstance(catalog, dict)
        packs = catalog.get("packs")
        if isinstance(packs, list) and any(
            isinstance(e, dict) and isinstance(e.get("slug"), str) for e in packs
        ):
            slugs = [e["slug"] for e in packs if isinstance(e, dict) and isinstance(e.get("slug"), str)]
            self.assertIn(SLUG, slugs, f"{SLUG} not encoded in CATALOG.json packs slugs")
            self.assertEqual(len(slugs), len(set(slugs)), "duplicate slugs in CATALOG.json")

    def test_bench_lines_parse_with_required_inspected_keys(self):
        # Inspected bench schema (tools/incodafab.py / sibling packs):
        # every non-empty line is a JSON object with exactly the keys
        # id, prompt, oracle_kind, oracle_spec. Re-asserted here as a
        # focused second-pass check independent of other bench tests.
        for split in BENCH_SPLITS:
            with self.subTest(split=split):
                records = load_bench_records(split)
                self.assertGreaterEqual(len(records), MIN_TASKS_PER_FILE)
                for lineno, record in records:
                    self.assertIsInstance(record, dict, f"bench/{split}.jsonl:{lineno} not an object")
                    self.assertEqual(
                        set(record.keys()), EXPECTED_BENCH_KEYS,
                        f"bench/{split}.jsonl:{lineno}: required inspected keys mismatch",
                    )
                    for key in EXPECTED_BENCH_KEYS:
                        self.assertIn(key, record)

    def test_layer02_heading_terms_appear_in_compiled_incoda(self):
        # At least three domain terms derived dynamically from layer
        # 02 headings must appear in compiled INCODA.md. Terms are
        # extracted from heading lines, not hardcoded phrases.
        layer02_path = PACK_DIR / "layers" / "02-skills.md"
        self.assertTrue(layer02_path.is_file(), "layers/02-skills.md missing")
        layer02_text = layer02_path.read_text(encoding="utf-8")
        headings = [ln for ln in layer02_text.splitlines() if ln.startswith("#")]
        self.assertGreaterEqual(len(headings), 3, "layer 02 has too few headings")
        stop = {"layer", "compressed", "skills", "and", "decision", "procedures",
                "systems", "performance", "profiling", "procedure", "the", "a", "to", "of"}
        candidates = []
        for heading in headings:
            cleaned = heading.lstrip("#").strip()
            # Drop parenthesised slug suffix and colon prefixes.
            cleaned = re.sub(r"\(.*?\)", " ", cleaned)
            cleaned = cleaned.split(":", 1)[-1]
            tokens = re.findall(r"[A-Za-z][A-Za-z0-9/-]+", cleaned)
            for tok in tokens:
                low = tok.lower()
                if low in stop or len(low) < 4:
                    continue
                # Bi-grams give stable multi-word domain terms.
                candidates.append(tok)
            words = [t for t in tokens if t.lower() not in stop and len(t) >= 4]
            for a, b in zip(words, words[1:]):
                candidates.append(f"{a} {b}")
        candidates = list(dict.fromkeys(candidates))
        self.assertGreaterEqual(len(candidates), 3, f"too few layer02 terms derived: {candidates!r}")
        incoda_text = self.incoda_path.read_text(encoding="utf-8")
        found = [c for c in candidates if c in incoda_text or c.lower() in incoda_text.lower()]
        self.assertGreaterEqual(
            len(found), 3,
            f"fewer than three layer02 heading terms in INCODA.md; found={found!r} candidates={candidates[:10]!r}",
        )

    def test_chr8212_nowhere_in_pack_bench_manifest_or_this_file(self):
        # chr(8212) is U+2014 EM DASH. It must appear nowhere in pack
        # text, bench, manifest, or this test file itself. This file
        # is checked via its own bytes (read through __file__).
        em = chr(8212)
        self.assertEqual(em, EM_DASH)
        this_file = pathlib.Path(__file__).resolve()
        self.assertNotIn(em.encode("utf-8"), this_file.read_bytes(), "chr(8212) in this test file")
        self.assertNotIn(em, this_file.read_text(encoding="utf-8"))
        # Catalog too, for completeness of the pack-text surface.
        catalog_path = ROOT / "CATALOG.json"
        if catalog_path.is_file():
            self.assertNotIn(em.encode("utf-8"), catalog_path.read_bytes())
        files = pack_text_files()
        self.assertTrue(files, "no pack text files discovered")
        for path in files:
            rel = path.relative_to(PACK_DIR).as_posix()
            with self.subTest(file=rel):
                raw = path.read_bytes()
                self.assertNotIn(em.encode("utf-8"), raw, f"{rel}: chr(8212) bytes present")
                self.assertNotIn(em, raw.decode("utf-8"), f"{rel}: chr(8212) present")

    def test_unseen_prompts_do_not_leak_into_compiled_pack(self):
        # Mirrors the validator holdout scan: the first 48 chars of a
        # long unseen prompt must not appear in INCODA.md (lowercased).
        incoda_low = self.incoda_path.read_text(encoding="utf-8").lower()
        for lineno, record in load_bench_records("unseen"):
            with self.subTest(line=lineno, task_id=record.get("id")):
                prompt_low = str(record.get("prompt") or "").strip().lower()
                if len(prompt_low) >= 48:
                    self.assertNotIn(prompt_low[:48], incoda_low)

    def test_no_pack_text_file_contains_em_dash_or_host_path(self):
        self.assertEqual(EM_DASH, chr(0x2014))
        files = pack_text_files()
        self.assertTrue(files, f"no text files found under {SLUG}/")
        present = {p.relative_to(PACK_DIR).as_posix() for p in files}
        for expected in EXPECTED_PACK_FILES:
            self.assertIn(expected, present, f"expected pack file missing: {expected}")
        for path in files:
            with self.subTest(file=path.relative_to(PACK_DIR).as_posix()):
                raw = path.read_bytes()
                self.assertNotIn(
                    EM_DASH_BYTES, raw, f"{path.name}: U+2014 em dash present"
                )
                text = raw.decode("utf-8")
                self.assertNotIn(
                    EM_DASH, text, f"{path.name}: U+2014 em dash present"
                )
                for marker in HOST_PATH_MARKERS:
                    self.assertNotIn(
                        marker,
                        text,
                        f"{path.name}: host path marker {marker!r} present",
                    )


if __name__ == "__main__":
    unittest.main()
