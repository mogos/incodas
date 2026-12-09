"""Pack bench leakage tests across every discovered pack.

Stdlib unittest only. Discovery is dynamic: every top-level directory
containing manifest.json, mirroring tools/incodafab.py (skipping
SKIP_DIRS and dot directories). No pack count is hardcoded.

Schema pinned from the real bench files and the validator: every
bench record in bench/dev.jsonl and bench/unseen.jsonl carries the
keys id, prompt, oracle_kind, and oracle_spec, with id and prompt
non-empty strings, oracle_kind a non-empty string, and oracle_spec
an object. No record may be empty.

Leakage invariants:
- ids and normalized prompts are unique within each split file;
- no normalized prompt and no full-record hash appears twice
  anywhere: not across dev/unseen of one pack and not in another pack;
- ids are namespaced per pack, so the cross-split and cross-pack id
  key is (pack slug, id). Raw ids such as "dev-01" intentionally
  recur in different packs in the current tree, so a bare raw id is
  not a global key; a verbatim record copied into another pack is
  still caught by its normalized prompt and its full-record hash.

The injected-duplicate tests build synthetic trees in a temporary
directory and run the same find_leakage logic used on the real tree,
proving by construction that a cross-split duplicate would fail.
"""

import hashlib
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent

SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}
SPLITS = ("dev", "unseen")
REQUIRED_KEYS = ("id", "prompt", "oracle_kind", "oracle_spec")


def discover_packs(root):
    """Top-level dirs containing manifest.json, mirroring the validator."""
    packs = []
    for child in sorted(pathlib.Path(root).iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "manifest.json").is_file():
            packs.append(child)
    return packs


def normalize_prompt(text):
    """Collapse whitespace runs, strip, and casefold a prompt string."""
    return " ".join(str(text).split()).casefold()


def record_hash(record):
    """SHA-256 of the canonical JSON spelling of a full bench record."""
    canonical = json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def find_leakage(root):
    """Return a sorted list of leakage/schema problem strings for a tree.

    An empty list means the tree is clean. Every problem names the
    pack, split, record id where known, and the violated invariant
    (qualified id, normalized prompt, or record hash), so tests can
    assert on the failure class instead of only on non-emptiness.
    """
    root = pathlib.Path(root)
    problems = []

    def problem(message):
        problems.append(message)

    packs = discover_packs(root)
    if not packs:
        problem("discovery: no pack directories with manifest.json found")
        return problems

    prompt_locations = {}
    hash_locations = {}
    qualified_id_locations = {}

    def index(seen, key, kind, location):
        prior = seen.get(key)
        if prior is not None:
            problem(f"{kind} duplicate: {location} repeats {prior} (key={key!r})")
        else:
            seen[key] = location

    for pack in packs:
        slug_dir = pack.name
        manifest_path = pack / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            problem(f"{slug_dir}: manifest.json unreadable or invalid JSON ({exc})")
            continue
        if not isinstance(manifest, dict):
            problem(f"{slug_dir}: manifest.json must be a JSON object")
            continue
        slug = manifest.get("slug")
        if slug != slug_dir:
            problem(
                f"{slug_dir}: manifest slug mismatch: slug={slug!r} directory={slug_dir!r}"
            )

        for split in SPLITS:
            path = pack / "bench" / f"{split}.jsonl"
            if not path.is_file():
                problem(f"{slug_dir}/{split}: missing bench/{split}.jsonl")
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                problem(f"{slug_dir}/{split}: bench file unreadable ({exc})")
                continue
            lines = [line for line in text.splitlines() if line.strip()]
            if not lines:
                problem(f"{slug_dir}/{split}: bench file has no records")
                continue

            split_ids = set()
            split_prompts = set()
            split_hashes = set()
            for lineno, line in enumerate(lines, 1):
                location_base = f"{slug_dir}/{split}:line{lineno}"
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    problem(f"{location_base}: invalid JSON ({exc})")
                    continue
                if not isinstance(record, dict) or not record:
                    problem(f"{location_base}: record is empty or not a JSON object")
                    continue
                missing = [key for key in REQUIRED_KEYS if key not in record]
                if missing:
                    problem(f"{location_base}: missing required keys {missing}")
                    continue

                rid = record["id"]
                prompt = record["prompt"]
                oracle_kind = record["oracle_kind"]
                if not isinstance(rid, str) or not rid.strip():
                    problem(f"{location_base}: id must be a non-empty string")
                    continue
                if not isinstance(prompt, str) or not prompt.strip():
                    problem(f"{location_base} id={rid}: prompt must be a non-empty string")
                    continue
                if not isinstance(oracle_kind, str) or not oracle_kind.strip():
                    problem(f"{location_base} id={rid}: oracle_kind must be a non-empty string")
                    continue
                if not isinstance(record["oracle_spec"], dict):
                    problem(f"{location_base} id={rid}: oracle_spec must be a JSON object")
                    continue

                location = f"{slug_dir}/{split} id={rid}"
                qualified_id = (slug_dir, rid)
                norm_prompt = normalize_prompt(prompt)
                digest = record_hash(record)

                if rid in split_ids:
                    problem(f"qualified id duplicate within split: {location} repeats id={rid!r}")
                split_ids.add(rid)
                if norm_prompt in split_prompts:
                    problem(
                        f"normalized prompt duplicate within split: {location} key={norm_prompt!r}"
                    )
                split_prompts.add(norm_prompt)
                if digest in split_hashes:
                    problem(f"record hash duplicate within split: {location} key={digest}")
                split_hashes.add(digest)

                index(qualified_id_locations, qualified_id, "qualified id", location)
                index(prompt_locations, norm_prompt, "normalized prompt", location)
                index(hash_locations, digest, "record hash", location)

    return sorted(problems)


def load_real_records():
    """Load {(pack_name, split): [records]} from the real tree."""
    loaded = {}
    for pack in discover_packs(ROOT):
        for split in SPLITS:
            path = pack / "bench" / f"{split}.jsonl"
            records = []
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    records.append(json.loads(line))
            loaded[(pack.name, split)] = records
    return loaded


def make_record(rid, prompt, oracle_kind="python_exec", oracle_spec=None):
    return {
        "id": rid,
        "prompt": prompt,
        "oracle_kind": oracle_kind,
        "oracle_spec": {"check": "synthetic"} if oracle_spec is None else oracle_spec,
    }


def write_pack(root, slug, dev_records, unseen_records, manifest_slug=None):
    pack = pathlib.Path(root) / slug
    bench = pack / "bench"
    bench.mkdir(parents=True)
    manifest = {"slug": slug if manifest_slug is None else manifest_slug}
    (pack / "manifest.json").write_text(json.dumps(manifest) + "\n", encoding="utf-8")
    for split, records in (("dev", dev_records), ("unseen", unseen_records)):
        text = "".join(json.dumps(rec, ensure_ascii=False) + "\n" for rec in records)
        (bench / f"{split}.jsonl").write_text(text, encoding="utf-8")
    return pack


class RealTreeLeakageTests(unittest.TestCase):
    def setUp(self):
        self.packs = discover_packs(ROOT)

    def test_discovers_packs_dynamically(self):
        self.assertGreaterEqual(len(self.packs), 1, "no packs discovered")
        names = [pack.name for pack in self.packs]
        self.assertEqual(names, sorted(names))
        for pack in self.packs:
            self.assertTrue((pack / "manifest.json").is_file(), pack.name)
        self.assertEqual(self.packs, discover_packs(ROOT), "discovery must be deterministic")

    def test_manifest_slug_matches_directory_name(self):
        self.assertGreaterEqual(len(self.packs), 1)
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
                self.assertIsInstance(manifest, dict)
                self.assertEqual(manifest.get("slug"), pack.name)

    def test_bench_files_exist_parse_and_records_nonempty(self):
        self.assertGreaterEqual(len(self.packs), 1)
        for pack in self.packs:
            for split in SPLITS:
                path = pack / "bench" / f"{split}.jsonl"
                with self.subTest(pack=pack.name, split=split):
                    self.assertTrue(path.is_file(), f"missing {path}")
                    self.assertGreater(path.stat().st_size, 0, f"empty {path}")
                    records = load_real_records()[(pack.name, split)]
                    self.assertGreaterEqual(len(records), 1)
                    for rec in records:
                        self.assertIsInstance(rec, dict)
                        self.assertTrue(rec, "bench record must not be empty")

    def test_required_keys_and_field_types(self):
        loaded = load_real_records()
        self.assertTrue(loaded)
        for (pack_name, split), records in sorted(loaded.items()):
            for rec in records:
                with self.subTest(pack=pack_name, split=split, id=rec.get("id")):
                    for key in REQUIRED_KEYS:
                        self.assertIn(key, rec)
                    self.assertIsInstance(rec["id"], str)
                    self.assertTrue(rec["id"].strip())
                    self.assertIsInstance(rec["prompt"], str)
                    self.assertTrue(rec["prompt"].strip())
                    self.assertIsInstance(rec["oracle_kind"], str)
                    self.assertTrue(rec["oracle_kind"].strip())
                    self.assertIsInstance(rec["oracle_spec"], dict)

    def test_ids_and_normalized_prompts_unique_within_split(self):
        loaded = load_real_records()
        for (pack_name, split), records in sorted(loaded.items()):
            with self.subTest(pack=pack_name, split=split):
                ids = [rec["id"] for rec in records]
                self.assertEqual(len(ids), len(set(ids)), f"duplicate ids in {pack_name}/{split}")
                prompts = [normalize_prompt(rec["prompt"]) for rec in records]
                self.assertEqual(
                    len(prompts), len(set(prompts)), f"duplicate prompts in {pack_name}/{split}"
                )

    def test_no_id_prompt_or_hash_leak_between_splits_or_packs(self):
        self.assertGreaterEqual(len(self.packs), 1)
        self.assertEqual(find_leakage(ROOT), [])
        loaded = load_real_records()
        seen_prompts = {}
        seen_hashes = {}
        seen_qualified_ids = {}
        for pack in self.packs:
            for split in SPLITS:
                for rec in loaded[(pack.name, split)]:
                    location = f"{pack.name}/{split} id={rec['id']}"
                    qualified_id = (pack.name, rec["id"])
                    self.assertNotIn(qualified_id, seen_qualified_ids, location)
                    seen_qualified_ids[qualified_id] = location
                    norm_prompt = normalize_prompt(rec["prompt"])
                    self.assertNotIn(norm_prompt, seen_prompts, location)
                    seen_prompts[norm_prompt] = location
                    digest = record_hash(rec)
                    self.assertNotIn(digest, seen_hashes, location)
                    seen_hashes[digest] = location

    def test_normalize_prompt_collapses_case_and_whitespace(self):
        self.assertEqual(normalize_prompt("  Hello   World\nAgain "), "hello world again")
        self.assertEqual(normalize_prompt("A\tB"), normalize_prompt("a b"))
        self.assertNotEqual(normalize_prompt("alpha beta"), normalize_prompt("alpha gamma"))


class InjectedDuplicateTests(unittest.TestCase):
    """By-construction proofs in temp trees using the real-tree logic."""

    def test_clean_synthetic_tree_has_no_leakage(self):
        with tempfile.TemporaryDirectory() as td:
            write_pack(
                td,
                "pack-a",
                [make_record("dev-01", "Alpha task prompt")],
                [make_record("unseen-01", "Beta task prompt")],
            )
            write_pack(
                td,
                "pack-b",
                [make_record("dev-01", "Gamma task prompt")],
                [make_record("unseen-01", "Delta task prompt")],
            )
            self.assertEqual(find_leakage(td), [])

    def test_injected_cross_split_verbatim_duplicate_is_detected(self):
        original = make_record("dev-01", "Copy me across the split boundary")
        with tempfile.TemporaryDirectory() as td:
            write_pack(td, "pack-a", [original], [dict(original)])
            problems = find_leakage(td)
            self.assertTrue(problems, "cross-split verbatim duplicate was not detected")
            joined = "\n".join(problems)
            self.assertIn("normalized prompt duplicate", joined)
            self.assertIn("record hash duplicate", joined)
            self.assertIn("qualified id duplicate", joined)

    def test_injected_cross_split_normalized_prompt_duplicate_is_detected(self):
        with tempfile.TemporaryDirectory() as td:
            write_pack(
                td,
                "pack-a",
                [make_record("dev-01", "Same Prompt Here")],
                [make_record("unseen-01", "  same   prompt\nHERE  ")],
            )
            problems = find_leakage(td)
            self.assertTrue(problems)
            self.assertIn("normalized prompt duplicate", "\n".join(problems))

    def test_injected_cross_pack_prompt_duplicate_is_detected(self):
        with tempfile.TemporaryDirectory() as td:
            write_pack(
                td,
                "pack-a",
                [make_record("dev-01", "Shared prompt across packs")],
                [make_record("unseen-01", "Pack A unseen prompt")],
            )
            write_pack(
                td,
                "pack-b",
                [make_record("dev-01", "Pack B dev prompt")],
                [make_record("unseen-01", "shared prompt ACROSS packs")],
            )
            problems = find_leakage(td)
            self.assertTrue(problems)
            self.assertIn("normalized prompt duplicate", "\n".join(problems))

    def test_injected_within_split_and_schema_faults_are_detected(self):
        cases = {}

        with tempfile.TemporaryDirectory() as td:
            write_pack(
                td,
                "pack-a",
                [
                    make_record("dev-01", "First prompt"),
                    make_record("dev-01", "Second prompt"),
                ],
                [make_record("unseen-01", "Unseen prompt")],
            )
            cases["within-split duplicate id"] = find_leakage(td)

        with tempfile.TemporaryDirectory() as td:
            write_pack(
                td,
                "pack-a",
                [make_record("dev-01", "Only dev prompt")],
                [make_record("unseen-01", "Only unseen prompt")],
                manifest_slug="someone-else",
            )
            cases["slug mismatch"] = find_leakage(td)

        with tempfile.TemporaryDirectory() as td:
            pack = write_pack(
                td,
                "pack-a",
                [{"id": "dev-01", "prompt": "Missing oracle keys"}],
                [make_record("unseen-01", "Unseen prompt")],
            )
            self.assertTrue(pack.is_dir())
            cases["missing required keys"] = find_leakage(td)

        with tempfile.TemporaryDirectory() as td:
            pack = write_pack(
                td,
                "pack-a",
                [make_record("dev-01", "Dev prompt")],
                [make_record("unseen-01", "Unseen prompt")],
            )
            (pack / "bench" / "unseen.jsonl").write_text("{not json}\n", encoding="utf-8")
            cases["malformed JSON line"] = find_leakage(td)

        for name, problems in cases.items():
            with self.subTest(case=name):
                self.assertTrue(problems, f"{name} was not detected")

    def test_real_record_copied_across_splits_in_temp_tree_is_detected(self):
        packs = discover_packs(ROOT)
        self.assertGreaterEqual(len(packs), 1)
        loaded = load_real_records()
        first_pack = packs[0].name
        dev_records = loaded[(first_pack, "dev")]
        unseen_records = loaded[(first_pack, "unseen")]
        self.assertTrue(dev_records)
        self.assertTrue(unseen_records)
        with tempfile.TemporaryDirectory() as td:
            write_pack(td, "pack-a", dev_records[:1], [dict(dev_records[0])])
            problems = find_leakage(td)
            self.assertTrue(problems, "real dev record in unseen split was not detected")
            self.assertIn("normalized prompt duplicate", "\n".join(problems))


if __name__ == "__main__":
    unittest.main()
