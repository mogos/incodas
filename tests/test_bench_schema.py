"""Bench schema tests learned from tools/incodafab.py and real bench files.

Self-contained stdlib unittest suite: no pytest, no imports from other
test files. Key definitions are mirrored from the validator after
inspection, and cross-checked against the validator source and the
empirical bench data at test time:

- validate_pack in tools/incodafab.py reads bench/dev.jsonl and
  bench/unseen.jsonl, requires a non-empty unique ``id`` per file,
  a truthy ``prompt``, and a truthy ``oracle_kind`` that belongs to
  SUPPORTED_ORACLES, and requires at least 2 tasks per split file.
- Across all 27 packs and both splits, every real bench record
  (122 records at inspection time) has exactly the keys
  ``id``, ``oracle_kind``, ``oracle_spec``, ``prompt`` with types
  str, str, dict, str. The intersection test below re-derives that
  set from the live files instead of trusting this comment.
"""

import json
import pathlib
import re
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"

# Mirrors SKIP_DIRS and discover_packs in tools/incodafab.py:
# top-level dirs, skipping SKIP_DIRS and dot dirs, that contain
# INCODA.md or manifest.json.
SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}

# Validator-enforced keys (t.get("id"), t.get("prompt"), oracle_kind
# membership in SUPPORTED_ORACLES in validate_pack).
VALIDATOR_REQUIRED_KEYS = ("id", "prompt", "oracle_kind")

# Empirical universal keys: intersection over every real bench record.
# oracle_spec is present as a dict in every inspected record, so the
# schema asserted here requires it alongside the validator keys.
REQUIRED_KEYS = ("id", "prompt", "oracle_kind", "oracle_spec")

# Mirrored from SUPPORTED_ORACLES in tools/incodafab.py; a test below
# parses the tool source and asserts this set matches it exactly.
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

SPLITS = ("dev", "unseen")
MIN_TASKS_PER_FILE = 2
EM_DASH = "\u2014"


def discover_packs(root):
    packs = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "INCODA.md").exists() or (child / "manifest.json").exists():
            packs.append(child)
    return packs


def parse_supported_oracles(tool_path):
    """Learn SUPPORTED_ORACLES by parsing tools/incodafab.py source."""
    text = tool_path.read_text(encoding="utf-8")
    match = re.search(r"SUPPORTED_ORACLES\s*=\s*\{(.*?)\n\}", text, re.S)
    if not match:
        raise AssertionError("SUPPORTED_ORACLES block not found in tools/incodafab.py")
    return set(re.findall(r'"([^"]+)"', match.group(1)))


def bench_files(packs):
    return [pack / "bench" / f"{split}.jsonl" for pack in packs for split in SPLITS]


def load_bench_records(path):
    """Parse one JSONL bench file, rejecting any schema violation.

    Mirrors the bench checks in validate_pack: each non-blank line
    must be a JSON object with the required keys, a non-empty unique
    string id, a non-empty prompt, a supported oracle_kind, no
    U+2014 em dash, and the file must hold at least 2 tasks.
    Raises AssertionError with file and line context on failure.
    """
    path = pathlib.Path(path)
    if not path.exists():
        raise AssertionError(f"{path}: bench file missing")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise AssertionError(f"{path}: not valid UTF-8 ({exc})") from exc
    if not text.strip():
        raise AssertionError(f"{path}: bench file is empty")

    records = []
    seen_ids = set()
    for idx, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if EM_DASH in line:
            raise AssertionError(f"{path}:{idx}: U+2014 em dash forbidden in bench record")
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise AssertionError(f"{path}:{idx}: bad JSON in bench record ({exc})") from exc
        if not isinstance(obj, dict):
            raise AssertionError(
                f"{path}:{idx}: bench record must be a JSON object, got {type(obj).__name__}"
            )
        missing = [key for key in REQUIRED_KEYS if key not in obj]
        if missing:
            raise AssertionError(f"{path}:{idx}: missing required keys {missing}")

        rid = obj["id"]
        if not isinstance(rid, str) or not rid.strip():
            raise AssertionError(f"{path}:{idx}: id must be a non-empty string")
        if rid in seen_ids:
            raise AssertionError(f"{path}:{idx}: duplicate id {rid!r}")
        seen_ids.add(rid)

        prompt = obj["prompt"]
        if not isinstance(prompt, str) or not prompt.strip():
            raise AssertionError(f"{path}:{idx}: prompt must be a non-empty string")

        oracle_kind = obj["oracle_kind"]
        if not isinstance(oracle_kind, str) or not oracle_kind.strip():
            raise AssertionError(f"{path}:{idx}: oracle_kind must be a non-empty string")
        if oracle_kind not in SUPPORTED_ORACLES:
            raise AssertionError(
                f"{path}:{idx}: unsupported oracle_kind {oracle_kind!r} "
                f"(supported: {sorted(SUPPORTED_ORACLES)})"
            )

        if not isinstance(obj["oracle_spec"], dict):
            raise AssertionError(
                f"{path}:{idx}: oracle_spec must be an object, "
                f"got {type(obj['oracle_spec']).__name__}"
            )
        records.append(obj)

    if len(records) < MIN_TASKS_PER_FILE:
        raise AssertionError(
            f"{path}: bench file needs >= {MIN_TASKS_PER_FILE} tasks (found {len(records)})"
        )
    return records


def valid_record(rid, oracle_kind="python_exec"):
    return {
        "id": rid,
        "prompt": f"Task prompt for {rid}: implement the described behaviour.",
        "oracle_kind": oracle_kind,
        "oracle_spec": {},
    }


class BenchSchemaTests(unittest.TestCase):
    def setUp(self):
        self.packs = discover_packs(ROOT)

    def test_discovers_all_27_packs(self):
        self.assertGreaterEqual(len(self.packs), 27, [p.name for p in self.packs])

    def test_required_keys_match_validator_source(self):
        source = TOOL.read_text(encoding="utf-8")
        # validate_pack bench/dev.jsonl and bench/unseen.jsonl paths.
        self.assertIn('"bench/dev.jsonl"', source)
        self.assertIn('"bench/unseen.jsonl"', source)
        # Validator reads id and prompt and gates on oracle_kind.
        self.assertIn('t.get("id")', source)
        self.assertIn('t.get("prompt")', source)
        self.assertIn('t.get("oracle_kind")', source)
        self.assertIn("SUPPORTED_ORACLES", source)
        for key in VALIDATOR_REQUIRED_KEYS:
            self.assertIn(key, REQUIRED_KEYS)
        self.assertEqual(SUPPORTED_ORACLES, parse_supported_oracles(TOOL))

    def test_required_keys_match_empirical_intersection(self):
        files = bench_files(self.packs)
        self.assertEqual(len(self.packs) * 2, len(files))
        intersection = None
        union = set()
        total = 0
        for path in files:
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                keys = set(json.loads(line).keys())
                intersection = keys if intersection is None else intersection & keys
                union |= keys
                total += 1
        self.assertGreater(total, 0)
        # Every real record carries exactly the asserted required keys.
        self.assertEqual(set(REQUIRED_KEYS), intersection)
        self.assertEqual(set(REQUIRED_KEYS), union)

    def test_every_pack_has_dev_and_unseen_bench_files(self):
        for pack in self.packs:
            for split in SPLITS:
                path = pack / "bench" / f"{split}.jsonl"
                with self.subTest(pack=pack.name, split=split):
                    self.assertTrue(path.exists(), f"missing {path}")
                    self.assertGreater(path.stat().st_size, 0, f"empty {path}")

    def test_every_bench_file_parses_with_required_keys(self):
        for pack in self.packs:
            for split in SPLITS:
                path = pack / "bench" / f"{split}.jsonl"
                with self.subTest(pack=pack.name, split=split):
                    records = load_bench_records(path)
                    self.assertGreaterEqual(len(records), MIN_TASKS_PER_FILE)
                    for rec in records:
                        for key in REQUIRED_KEYS:
                            self.assertIn(key, rec)
                        self.assertIsInstance(rec["id"], str)
                        self.assertTrue(rec["id"].strip())
                        self.assertIsInstance(rec["prompt"], str)
                        self.assertTrue(rec["prompt"].strip())
                        self.assertIn(rec["oracle_kind"], SUPPORTED_ORACLES)
                        self.assertIsInstance(rec["oracle_spec"], dict)

    def test_ids_unique_and_content_nonempty_within_each_file(self):
        # Direct re-parse independent of load_bench_records internals.
        for path in bench_files(self.packs):
            with self.subTest(file=f"{path.parent.parent.name}/{path.name}"):
                ids = []
                for line in path.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    obj = json.loads(line)
                    self.assertIsInstance(obj, dict)
                    ids.append(obj["id"])
                    self.assertTrue(str(obj["prompt"]).strip())
                self.assertGreaterEqual(len(ids), MIN_TASKS_PER_FILE)
                self.assertEqual(len(ids), len(set(ids)), f"duplicate ids in {path}")
                self.assertTrue(all(str(i).strip() for i in ids))

    def test_discovery_is_deterministic(self):
        again = discover_packs(ROOT)
        self.assertEqual([str(p) for p in self.packs], [str(p) for p in again])
        self.assertEqual(bench_files(self.packs), bench_files(again))

    def test_valid_tmp_fixture_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "dev.jsonl"
            lines = [json.dumps(valid_record("tmp-dev-01")), json.dumps(valid_record("tmp-dev-02"))]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            records = load_bench_records(path)
            self.assertEqual(["tmp-dev-01", "tmp-dev-02"], [r["id"] for r in records])

    def test_malformed_jsonl_negative_fixture_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "dev.jsonl"
            good = json.dumps(valid_record("tmp-dev-01"))
            path.write_text(good + "\n{not valid json\n", encoding="utf-8")
            with self.assertRaises(AssertionError) as ctx:
                load_bench_records(path)
            message = str(ctx.exception)
            self.assertIn("bad JSON", message)
            self.assertIn(":2:", message)

    def test_negative_fixtures_are_rejected(self):
        cases = {}

        missing_key = valid_record("tmp-dev-02")
        del missing_key["oracle_spec"]
        cases["missing required key"] = [valid_record("tmp-dev-01"), missing_key]

        cases["duplicate id"] = [valid_record("tmp-dev-01"), valid_record("tmp-dev-01")]

        empty_prompt = valid_record("tmp-dev-02")
        empty_prompt["prompt"] = "   "
        cases["empty prompt"] = [valid_record("tmp-dev-01"), empty_prompt]

        empty_id = valid_record("tmp-dev-02")
        empty_id["id"] = ""
        cases["empty id"] = [valid_record("tmp-dev-01"), empty_id]

        cases["unsupported oracle_kind"] = [
            valid_record("tmp-dev-01"),
            valid_record("tmp-dev-02", oracle_kind="no_such_oracle"),
        ]

        bad_spec = valid_record("tmp-dev-02")
        bad_spec["oracle_spec"] = ["not", "an", "object"]
        cases["non-object oracle_spec"] = [valid_record("tmp-dev-01"), bad_spec]

        cases["single task file"] = [valid_record("tmp-dev-01")]

        for name, records in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                path = pathlib.Path(tmp) / "dev.jsonl"
                path.write_text(
                    "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8"
                )
                with self.assertRaises(AssertionError):
                    load_bench_records(path)

    def test_non_object_jsonl_negative_fixture_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "dev.jsonl"
            lines = [json.dumps(valid_record("tmp-dev-01")), json.dumps(["not", "an", "object"])]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaises(AssertionError) as ctx:
                load_bench_records(path)
            self.assertIn("JSON object", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
