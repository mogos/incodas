"""Adversarial determinism tests for the two sidora CLI scripts.

Stdlib unittest only. Every fixture lives under a hermetic
TemporaryDirectory, ROOT is derived from this file, and nothing writes
outside those tempdirs: the real corpus, catalog, receipts, and sidora
sources are never touched. No pack count is hardcoded; expectations are
derived from the tiny fixtures built here.

CLI surface under test is only what already exists in each script and
is probed through ``--help`` at runtime:

* ``sidora/build_sft_corpus.py``: ``--root``, ``--out-dir``, ``--seed``.
  Two runs over a tiny shuffled and duplicated corpus fixture (pack
  creation order, layer creation order, JSONL row order, receipt
  result order, and duplicated rows all permuted with a seeded RNG)
  must produce byte-identical output trees, even under different
  PYTHONHASHSEED values. A missing root (or a root with no manifests)
  must exit nonzero without creating the output directory.
* ``sidora/train_and_eval_1v1.py``: ``--root``, ``--seed`` and the
  CPU-only ``--scoreboard-only`` mode (GPU training needs torch/CUDA
  and is out of scope). Its pre-existing output location is derived
  from ``--root`` as ``sidora/SCOREBOARD-1V1.json`` and its
  ``generated_at`` field is a wall-clock timestamp with no pinning
  option in the CLI, so determinism is asserted on the raw file bytes
  with exactly that one timestamp line removed, plus a canonical JSON
  comparison of the parsed remainder. A missing root must exit
  nonzero without creating any output.

A test is skipped only when ``--help`` shows a required option for
that test genuinely does not exist in the script as shipped.
"""

import json
import os
import pathlib
import random
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BUILD_SCRIPT = ROOT / "sidora" / "build_sft_corpus.py"
TRAIN_SCRIPT = ROOT / "sidora" / "train_and_eval_1v1.py"
SEED = 1234

_HELP_CACHE = {}


def _run_cli(script, args, cwd, hashseed="0"):
    env = dict(os.environ)
    env.pop("SOURCE_DATE_EPOCH", None)
    env["PYTHONHASHSEED"] = str(hashseed)
    return subprocess.run(
        [sys.executable, str(script)] + [str(a) for a in args],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(cwd),
        env=env,
    )


def _help_has(script, option):
    key = (str(script), option)
    if key not in _HELP_CACHE:
        proc = _run_cli(script, ["--help"], ROOT)
        _HELP_CACHE[key] = proc.returncode == 0 and option in proc.stdout
    return _HELP_CACHE[key]


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.write_text(text, encoding="utf-8")
    return path


def _output_tree(out_dir):
    out_dir = pathlib.Path(out_dir)
    if not out_dir.is_dir():
        return None
    tree = {}
    for path in sorted(out_dir.rglob("*")):
        if path.is_file():
            tree[path.relative_to(out_dir).as_posix()] = path.read_bytes()
    return tree


# Tiny corpus fixture definition. Expectations below are derived from
# these lengths, never from any real repository pack count.
FIXTURE_PACKS = ["alpha-pack", "zeta-pack"]
FIXTURE_LAYERS = {
    "00-core.md": "Core invariant body for the fixture domain alpha.",
    "01-rules.md": "Rule body: validate every input and stay deterministic.",
}
FIXTURE_DEV_TASKS = [
    {"id": "d1", "prompt": "Explain semaphore queues for harbor cranes briefly."},
    {"id": "d2", "prompt": "Describe lunar greenhouse irrigation cycles clearly."},
]
FIXTURE_DEV_RESULTS = [
    {"id": "d2", "passed": True, "response": "Lunar greenhouse answer body."},
    {"id": "d1", "passed": True, "response": "Harbor crane answer body."},
]
FIXTURE_UNSEEN = [
    {"id": "u1", "prompt": "Quantum lanterns orbit violet harbor surveillance engines."},
    {"id": "u2", "prompt": "Velvet telescopes photograph amber canyon fossils remotely."},
]
EXPECTED_PER_PACK_EXAMPLES = len(FIXTURE_LAYERS) + len(FIXTURE_DEV_TASKS)


def _build_corpus_root(base, slug_order, rng, duplicate):
    """Build a fixture root; optionally shuffle rows and duplicate them."""
    root = pathlib.Path(base) / "incodas"
    for slug in slug_order:
        pack = root / slug
        (pack / "layers").mkdir(parents=True, exist_ok=True)
        (pack / "bench").mkdir(parents=True, exist_ok=True)
        (pack / "manifest.json").write_text(
            json.dumps({"slug": slug}), encoding="utf-8"
        )
        layer_items = list(FIXTURE_LAYERS.items())
        if duplicate:
            rng.shuffle(layer_items)
        for filename, body in layer_items:
            (pack / "layers" / filename).write_text(body, encoding="utf-8")

        def variant(rows):
            rows = [dict(r) for r in rows]
            if duplicate:
                rows = rows + [dict(r) for r in rows]
                rng.shuffle(rows)
            return rows

        _write_jsonl(pack / "bench" / "unseen.jsonl", variant(FIXTURE_UNSEEN))
        _write_jsonl(pack / "bench" / "dev.jsonl", variant(FIXTURE_DEV_TASKS))
        receipt = {"adapted": {"results": variant(FIXTURE_DEV_RESULTS)}}
        (pack / "EVAL-RECEIPT-dev.json").write_text(
            json.dumps(receipt), encoding="utf-8"
        )
    return root


def _build_scoreboard_root(base, slug_order, duplicate):
    """Build a fixture root plus a corpus dir for train_and_eval_1v1."""
    root = pathlib.Path(base) / "incodas"
    rng = random.Random(SEED)
    for slug in slug_order:
        pack = root / slug
        (pack / "bench").mkdir(parents=True, exist_ok=True)
        (pack / "manifest.json").write_text(
            json.dumps(
                {"slug": slug, "status": "verified", "est_tokens": 4242}
            ),
            encoding="utf-8",
        )
        _write_jsonl(pack / "bench" / "unseen.jsonl", FIXTURE_UNSEEN)
        receipt = {
            "task_count": len(FIXTURE_UNSEEN),
            "baseline": {"passed": 1, "total": len(FIXTURE_UNSEEN)},
            "adapted": {"passed": 2, "total": len(FIXTURE_UNSEEN)},
            "lift_pp": 50.0,
        }
        (pack / "EVAL-RECEIPT-unseen.json").write_text(
            json.dumps(receipt), encoding="utf-8"
        )
    corpus_dir = pathlib.Path(base) / "corpus"
    for slug in FIXTURE_PACKS:
        rows = [
            {
                "slug": slug,
                "source": "fixture",
                "messages": [
                    {"role": "system", "content": "fixture system"},
                    {"role": "user", "content": "fixture user prompt"},
                    {"role": "assistant", "content": "fixture answer"},
                ],
            }
        ]
        if duplicate:
            rows = rows + [dict(rows[0]), dict(rows[0])]
            rng.shuffle(rows)
        _write_jsonl(corpus_dir / (slug + ".train.jsonl"), rows)
    return root, corpus_dir


class BuildCorpusDeterminismTests(unittest.TestCase):
    def _require_options(self, *options):
        for option in options:
            if not _help_has(BUILD_SCRIPT, option):
                self.skipTest(
                    "required CLI option genuinely absent from "
                    "build_sft_corpus.py --help: " + option
                )

    def test_help_exits_zero_and_lists_core_options(self):
        self.assertTrue(BUILD_SCRIPT.is_file())
        proc = _run_cli(BUILD_SCRIPT, ["--help"], ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--root", "--out-dir", "--seed"):
            self.assertIn(option, proc.stdout)

    def test_two_runs_shuffled_and_duplicated_byte_identical(self):
        self._require_options("--root", "--out-dir", "--seed")
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rng = random.Random(SEED)
            root_a = _build_corpus_root(
                base / "a", FIXTURE_PACKS, rng, duplicate=False
            )
            root_b = _build_corpus_root(
                base / "b", list(reversed(FIXTURE_PACKS)), rng, duplicate=True
            )
            out_a = base / "out-a"
            out_b = base / "out-b"
            out_a2 = base / "out-a2"
            runs = [
                _run_cli(
                    BUILD_SCRIPT,
                    ["--root", root_a, "--out-dir", out_a, "--seed", SEED],
                    base / "a",
                    hashseed="0",
                ),
                _run_cli(
                    BUILD_SCRIPT,
                    ["--root", root_b, "--out-dir", out_b, "--seed", SEED],
                    base / "b",
                    hashseed="12345",
                ),
                _run_cli(
                    BUILD_SCRIPT,
                    ["--root", root_a, "--out-dir", out_a2, "--seed", SEED],
                    base / "a",
                    hashseed="987",
                ),
            ]
            for proc in runs:
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertTrue(
                    proc.stdout.startswith("SIDORA_CORPUS_READY ")
                )
            trees = [_output_tree(o) for o in (out_a, out_b, out_a2)]
            for tree in trees:
                self.assertIsNotNone(tree)
                self.assertTrue(tree)
            self.assertEqual(trees[0], trees[1])
            self.assertEqual(trees[0], trees[2])

            manifest = json.loads(
                trees[0]["corpus_manifest.json"].decode("utf-8")
            )
            self.assertEqual(manifest["total_packs"], len(FIXTURE_PACKS))
            self.assertEqual(
                manifest["total_train_examples"],
                EXPECTED_PER_PACK_EXAMPLES * len(FIXTURE_PACKS),
            )
            self.assertEqual(
                [p["slug"] for p in manifest["packs"]], sorted(FIXTURE_PACKS)
            )
            for pack_entry in manifest["packs"]:
                self.assertEqual(
                    pack_entry["train_examples"], EXPECTED_PER_PACK_EXAMPLES
                )
                self.assertEqual(
                    pack_entry["unseen_tasks"], len(FIXTURE_UNSEEN)
                )
            # No absolute temp path leaks into any output byte.
            for rel, raw in trees[0].items():
                self.assertNotIn(str(base).encode("utf-8"), raw, rel)
            # Duplicated fixture rows collapsed: no duplicate lines.
            for slug in FIXTURE_PACKS:
                lines = trees[0][slug + ".train.jsonl"].decode(
                    "utf-8"
                ).splitlines()
                self.assertEqual(len(lines), EXPECTED_PER_PACK_EXAMPLES)
                self.assertEqual(len(lines), len(set(lines)))

    def test_missing_root_exits_nonzero_without_creating_output(self):
        self._require_options("--root", "--out-dir")
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            missing_root = base / "does-not-exist"
            out_dir = base / "should-not-be-created"
            proc = _run_cli(
                BUILD_SCRIPT,
                ["--root", missing_root, "--out-dir", out_dir, "--seed", SEED],
                base,
            )
            self.assertNotEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(out_dir.exists())
            self.assertFalse(missing_root.exists())

    def test_empty_root_without_manifests_exits_nonzero_without_output(self):
        self._require_options("--root", "--out-dir")
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            empty_root = base / "empty-root"
            empty_root.mkdir()
            out_dir = base / "should-not-be-created"
            proc = _run_cli(
                BUILD_SCRIPT,
                ["--root", empty_root, "--out-dir", out_dir, "--seed", SEED],
                base,
            )
            self.assertNotEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(out_dir.exists())


class TrainScoreboardDeterminismTests(unittest.TestCase):
    def _require_options(self, *options):
        for option in options:
            if not _help_has(TRAIN_SCRIPT, option):
                self.skipTest(
                    "required CLI option genuinely absent from "
                    "train_and_eval_1v1.py --help: " + option
                )

    def _scoreboard_path(self, root):
        return pathlib.Path(root) / "sidora" / "SCOREBOARD-1V1.json"

    def test_help_exits_zero_and_lists_core_options(self):
        self.assertTrue(TRAIN_SCRIPT.is_file())
        proc = _run_cli(TRAIN_SCRIPT, ["--help"], ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--root", "--seed", "--scoreboard-only"):
            self.assertIn(option, proc.stdout)

    def test_two_runs_shuffled_and_duplicated_identical(self):
        self._require_options("--root", "--seed", "--scoreboard-only")
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root_a, corpus_a = _build_scoreboard_root(
                base / "a", FIXTURE_PACKS, duplicate=False
            )
            root_b, corpus_b = _build_scoreboard_root(
                base / "b", list(reversed(FIXTURE_PACKS)), duplicate=True
            )
            raws = []
            parsed = []
            runs = [
                (root_a, corpus_a, "0"),
                (root_b, corpus_b, "12345"),
                (root_a, corpus_a, "987"),
            ]
            for root, corpus_dir, hashseed in runs:
                proc = _run_cli(
                    TRAIN_SCRIPT,
                    [
                        "--root", root,
                        "--corpus-dir", corpus_dir,
                        "--seed", SEED,
                        "--slugs", "all",
                        "--scoreboard-only",
                    ],
                    base,
                    hashseed=hashseed,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                out_path = self._scoreboard_path(root)
                self.assertTrue(out_path.is_file())
                raw = out_path.read_bytes()
                raws.append(raw)
                body = json.loads(raw.decode("utf-8"))
                body.pop("generated_at", None)
                parsed.append(body)
            # Byte-identical output apart from the single wall-clock
            # generated_at line, for which the pre-existing CLI offers
            # no pinning option.
            stripped = [
                re.sub(br'"generated_at": "[^"]*",\n', b"", raw) for raw in raws
            ]
            self.assertEqual(stripped[0], stripped[1])
            self.assertEqual(stripped[0], stripped[2])
            self.assertEqual(parsed[0], parsed[1])
            self.assertEqual(parsed[0], parsed[2])
            self.assertEqual(parsed[0]["total_packs"], len(FIXTURE_PACKS))
            self.assertEqual(parsed[0]["seed"], SEED)
            self.assertEqual(
                [row["slug"] for row in parsed[0]["matrix"]],
                sorted(FIXTURE_PACKS),
            )
            canonical = [
                json.dumps(p, sort_keys=True, separators=(",", ":")).encode(
                    "utf-8"
                )
                for p in parsed
            ]
            self.assertEqual(canonical[0], canonical[1])
            self.assertEqual(canonical[0], canonical[2])

    def test_missing_root_exits_nonzero_without_creating_output(self):
        self._require_options("--root", "--scoreboard-only")
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            missing_root = base / "does-not-exist"
            proc = _run_cli(
                TRAIN_SCRIPT,
                [
                    "--root", missing_root,
                    "--seed", SEED,
                    "--slugs", "all",
                    "--scoreboard-only",
                ],
                base,
            )
            self.assertNotEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(missing_root.exists())
            self.assertFalse(self._scoreboard_path(missing_root).exists())


if __name__ == "__main__":
    unittest.main()
