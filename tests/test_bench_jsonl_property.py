"""Property and fuzz tests for bench JSONL files across all packs.

Stdlib unittest only: no pytest, no network, no file writes outside
temporary parsing of in-memory text.

Discovery mirrors the validator in tools/incodafab.py: top-level
directories containing manifest.json, skipping tools, docs, _star,
sidora, evals, and dot directories. No exact pack count is hardcoded;
the discovered set is whatever the current tree contains.

Surveyed invariants codified here (verified against the current tree
before writing these tests): every discovered pack has bench/dev.jsonl
and bench/unseen.jsonl, each file is non-empty, and every line parses
as a JSON object with no interior blank lines. Only those universal
invariants are asserted against the real tree; deeper record schema
checks live in tests/test_bench_schema.py.

The local parser helper below pins one spelling: JSONL text is one
JSON object per line, blank lines anywhere are rejected, and any
malformed line raises ValueError (never a leaked JSONDecodeError
subclass detail as a distinct contract, and never IndexError or
similar). Synthetic round-trip cases use random.Random(20240501).
"""

import json
import pathlib
import random
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent

SKIP_DIRS = frozenset({"tools", "docs", "_star", "sidora", "evals"})
SPLITS = ("dev", "unseen")
SEED = 20240501


def discover_packs(root):
    """Top-level dirs containing manifest.json, mirroring the validator."""
    packs = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "manifest.json").exists():
            packs.append(child)
    return packs


def parse_jsonl_line(line, line_number=1):
    """Parse one JSONL line; require a JSON object; raise ValueError."""
    if not line.strip():
        raise ValueError(f"line {line_number}: blank line is not a JSON record")
    try:
        obj = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ValueError(f"line {line_number}: invalid JSON ({exc})") from exc
    if not isinstance(obj, dict):
        raise ValueError(
            f"line {line_number}: top-level JSON value must be an object, "
            f"got {type(obj).__name__}"
        )
    return obj


def parse_jsonl_text(text):
    """Parse JSONL text into a list of dicts; raise ValueError if malformed.

    Empty text, any blank line (including an interior blank line), any
    line that is not valid JSON, and any line whose top-level JSON
    value is not an object are all rejected with ValueError. A single
    trailing newline on the last record is fine because splitlines()
    does not yield a phantom blank line for it.
    """
    if not isinstance(text, str):
        raise ValueError(f"JSONL text must be str, got {type(text).__name__}")
    if text == "":
        raise ValueError("empty JSONL text")
    lines = text.splitlines()
    if not lines:
        raise ValueError("empty JSONL text")
    return [parse_jsonl_line(line, idx) for idx, line in enumerate(lines, 1)]


def _gen_scalar(rng):
    return rng.choice(
        [
            None,
            True,
            False,
            0,
            1,
            -1,
            127,
            -129,
            2**31 - 1,
            -(2**31),
            2.5,
            -0.0,
            "",
            "x",
            "bench record",
            "caf\u00e9",
            "\u4e2d\u6587",
            "with \"quotes\" and \\ slash",
            "tab\\tchar",
        ]
    )


def _gen_value(rng, depth=0):
    choices = ["scalar", "scalar", "list", "dict"]
    kind = rng.choice(choices if depth < 3 else ["scalar", "scalar"])
    if kind == "scalar":
        return _gen_scalar(rng)
    if kind == "list":
        return [_gen_value(rng, depth + 1) for _ in range(rng.randint(0, 4))]
    return {
        f"k{i}_{rng.choice(['a', 'b', 'z', '\\u00e9'])}": _gen_value(rng, depth + 1)
        for i in range(rng.randint(0, 4))
    }


def _gen_record(rng, idx):
    return {
        "id": f"synthetic-{idx:03d}",
        "prompt": _gen_scalar(rng) if isinstance(_gen_scalar(rng), str) else "prompt text",
        "value": _gen_value(rng),
        "seq": idx,
    }


def encode_records(records):
    return "".join(
        json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n" for rec in records
    )


class RealBenchTreeTests(unittest.TestCase):
    def setUp(self):
        self.packs = discover_packs(ROOT)

    def test_discovers_at_least_one_pack_without_hardcoded_count(self):
        self.assertGreaterEqual(len(self.packs), 1, "no packs discovered")
        for pack in self.packs:
            self.assertTrue((pack / "manifest.json").exists(), pack.name)

    def test_discovery_skips_excluded_and_dot_dirs(self):
        names = {p.name for p in self.packs}
        for skipped in SKIP_DIRS:
            self.assertNotIn(skipped, names)
        for name in names:
            self.assertFalse(name.startswith("."), name)

    def test_discovery_is_deterministic(self):
        self.assertEqual(self.packs, discover_packs(ROOT))
        names = [p.name for p in self.packs]
        self.assertEqual(names, sorted(names))

    def test_every_pack_has_nonempty_dev_and_unseen_bench_files(self):
        self.assertGreaterEqual(len(self.packs), 1)
        for pack in self.packs:
            for split in SPLITS:
                path = pack / "bench" / f"{split}.jsonl"
                with self.subTest(pack=pack.name, split=split):
                    self.assertTrue(path.exists(), f"missing {path}")
                    self.assertGreater(path.stat().st_size, 0, f"empty {path}")

    def test_every_bench_line_parses_as_json_object(self):
        self.assertGreaterEqual(len(self.packs), 1)
        for pack in self.packs:
            for split in SPLITS:
                path = pack / "bench" / f"{split}.jsonl"
                with self.subTest(pack=pack.name, split=split):
                    text = path.read_text(encoding="utf-8")
                    records = parse_jsonl_text(text)
                    self.assertGreaterEqual(len(records), 1)
                    for rec in records:
                        self.assertIsInstance(rec, dict)


class SyntheticRoundTripTests(unittest.TestCase):
    def test_seeded_generated_records_round_trip(self):
        rng = random.Random(SEED)
        records = [_gen_record(rng, i) for i in range(120)]
        text = encode_records(records)
        parsed = parse_jsonl_text(text)
        self.assertEqual(parsed, records)
        # Re-encoding the parsed records reproduces the same text.
        self.assertEqual(encode_records(parsed), text)

    def test_seeded_generation_is_reproducible(self):
        rng_a = random.Random(SEED)
        records_a = [_gen_record(rng_a, i) for i in range(40)]
        rng_b = random.Random(SEED)
        records_b = [_gen_record(rng_b, i) for i in range(40)]
        self.assertEqual(records_a, records_b)
        self.assertEqual(encode_records(records_a), encode_records(records_b))

    def test_fixed_boundary_records_round_trip(self):
        records = [
            {},
            {"id": "only"},
            {"id": "", "prompt": "", "nested": {"a": [0, None, True, False]}},
            {"ints": [0, 1, -1, 2**63 - 1, -(2**63)]},
            {"text": "caf\u00e9 \u4e2d\u6587", "empty_list": [], "empty_obj": {}},
        ]
        text = encode_records(records)
        self.assertEqual(parse_jsonl_text(text), records)

    def test_single_record_without_trailing_newline(self):
        self.assertEqual(parse_jsonl_text('{"id": "a"}'), [{"id": "a"}])
        self.assertEqual(parse_jsonl_text('{"id": "a"}\n'), [{"id": "a"}])


class MalformedJsonlTests(unittest.TestCase):
    def assert_rejected(self, text):
        with self.assertRaises(ValueError):
            parse_jsonl_text(text)

    def test_unterminated_object_rejected(self):
        self.assert_rejected('{"id": "x", "prompt": ')

    def test_trailing_comma_rejected(self):
        self.assert_rejected('{"id": "x",}')

    def test_top_level_json_array_line_rejected(self):
        self.assert_rejected('[{"id": "x"}]\n')
        self.assert_rejected('[1, 2, 3]')

    def test_interior_blank_line_rejected(self):
        self.assert_rejected('{"id": "a"}\n\n{"id": "b"}\n')

    def test_other_malformed_cases_rejected(self):
        cases = {
            "empty text": "",
            "blank only": "\n",
            "trailing blank line": '{"id": "a"}\n\n',
            "leading blank line": '\n{"id": "a"}\n',
            "not json": "not json\n",
            "top-level number": "42\n",
            "top-level string": '"hello"\n',
            "top-level null": "null\n",
            "two objects on one line": '{"id": "a"} {"id": "b"}\n',
            "second line malformed": '{"id": "a"}\n{"id": }\n',
            "second line array": '{"id": "a"}\n[1, 2]\n',
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                self.assert_rejected(text)


if __name__ == "__main__":
    unittest.main()
