"""CLI surface determinism tests for tools/incodafab.py.

Every test drives the real CLI with subprocess and sys.executable
against a hermetic tempfile workspace copy of synthetic 5-layer packs.
Pack counts are always derived from the number of packs built (or, for
the live repo check, from dynamic manifest discovery in the same run);
no live registry count is hardcoded. Repeated runs must be byte
identical, discovered pack order is sorted, argparse failures exit 2,
and stdout/stderr must contain no absolute host paths and no U+2014.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import pathlib
import random
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"
EM_DASH = chr(8212)
SEED = 1234

VALIDATED_RE = re.compile(
    r"VALIDATED (\d+) Incoda packs cleanly "
    r"\((\d+) 5-layer compiled, 0 errors, all <= (\d+) tok\)\n"
)


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "incodafab_cli_surface_under_test", TOOL
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FAB = _load_module()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _layer_texts(slug):
    return {
        "00-persona.md": "CLI surface persona for %s fixture pack." % slug,
        "01-rules.md": "CLI surface rules: sorted, deterministic output.",
        "02-skills.md": "CLI surface skills: seeded shuffles, exact runs.",
        "03-tools-scripts.md": "CLI surface tools: real subprocess CLI only.",
        "04-exemplars.md": "CLI surface exemplars: repeats stay identical.",
    }


def _bench_tasks(slug, split):
    return [
        {
            "id": "%s-%s-01" % (slug, split),
            "prompt": "Small helper task %s %s one." % (slug, split),
            "oracle_kind": "python_exec",
        },
        {
            "id": "%s-%s-02" % (slug, split),
            "prompt": "Small helper task %s %s two." % (slug, split),
            "oracle_kind": "python_exec",
        },
    ]


def build_pack(root, slug, tier="standard"):
    """Build a valid synthetic pack in a tempfile root copy."""
    root = pathlib.Path(root)
    pack = root / slug
    (pack / "layers").mkdir(parents=True)
    (pack / "bench").mkdir(parents=True)
    for name, txt in _layer_texts(slug).items():
        (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")
    probe = {"version": "1.0.0", "tier": tier}
    compiled, _names = FAB.compile_layers_bytes(pack, probe)
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "CLI Surface Fixture %s" % slug,
        "version": "1.0.0",
        "tier": tier,
        "domain": "cli_surface_determinism",
        "oracle_kind": "python_exec",
        "token_budget": FAB.TIER_CEILINGS[tier],
        "actual_tokens_est": FAB.est_tokens(compiled.decode("utf-8")),
        "byte0_sha256": _sha(compiled),
        "layers_sha256": _sha(compiled),
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }
    (pack / "INCODA.md").write_bytes(compiled)
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    for split in ("dev", "unseen"):
        tasks = _bench_tasks(slug, split)
        (pack / "bench" / ("%s.jsonl" % split)).write_text(
            "".join(json.dumps(t) + "\n" for t in tasks), encoding="utf-8"
        )
    return pack


def order_key(name):
    return (name.casefold(), name)


class CliSurfaceBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="incodafab_cli_surface_")
        self.addCleanup(self._tmp.cleanup)
        self.tmp_root = pathlib.Path(self._tmp.name)
        self.real_paths = {
            str(self.tmp_root),
            str(self.tmp_root.resolve()),
            str(ROOT),
            str(ROOT.resolve()),
        }
        try:
            home = str(pathlib.Path.home())
        except (OSError, RuntimeError, ValueError):
            home = ""
        if home and home != "/":
            self.real_paths.add(home)

    def run_cli(self, args, cwd=None):
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = "0"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run(
            [sys.executable, str(TOOL)] + list(args),
            cwd=str(cwd or self.tmp_root),
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )

    def validate(self, root, min_packs):
        return self.run_cli(
            [
                "validate",
                "--root",
                str(root),
                "--min-packs",
                str(min_packs),
            ]
        )

    def make_tree(self, slugs, dirname="tree"):
        root = self.tmp_root / dirname
        root.mkdir(parents=True)
        for slug in slugs:
            build_pack(root, slug)
        return root

    def shuffled_slugs(self, base):
        rng = random.Random(SEED)
        creation = list(base)
        rng.shuffle(creation)
        return creation

    def assert_clean(self, result, scrub=()):
        combined = result.stdout + result.stderr
        for token in scrub:
            if token:
                combined = combined.replace(str(token), "")
        self.assertNotIn(EM_DASH, combined)
        self.assertNotIn(EM_DASH.encode("utf-8"), combined.encode("utf-8"))
        for real in self.real_paths:
            self.assertNotIn(real, combined)
        self.assertIsNone(re.search(r"/(?:home|Users)/[^/\s]+/", combined))
        self.assertNotIn("/data/.worktrees/", combined)
        self.assertNotIn("Traceback", combined)

    def parse_validated(self, result):
        match = VALIDATED_RE.fullmatch(result.stdout)
        self.assertIsNotNone(match, "unexpected stdout: %r" % (result.stdout,))
        self.assertEqual(result.stderr, "")
        return (
            int(match.group(1)),
            int(match.group(2)),
            int(match.group(3)),
        )


class TestValidateSurface(CliSurfaceBase):
    def test_validate_minimal_synthetic_tree_exits_zero(self):
        root = self.make_tree(["solo-pack"])
        result = self.validate(root, 1)
        self.assertEqual(result.returncode, 0, result.stderr)
        count, layered, ceiling = self.parse_validated(result)
        self.assertEqual(count, 1)
        self.assertEqual(layered, 1)
        self.assertEqual(ceiling, FAB.TOKEN_CEILING)
        self.assert_clean(result)

    def test_validate_counts_derived_dynamically_for_many_packs(self):
        slugs = ["zeta-pack", "alpha-pack", "mid-pack", "beta-pack"]
        root = self.make_tree(self.shuffled_slugs(slugs))
        result = self.validate(root, len(slugs))
        self.assertEqual(result.returncode, 0, result.stderr)
        count, layered, _ceiling = self.parse_validated(result)
        self.assertEqual(count, len(slugs))
        self.assertEqual(layered, len(slugs))
        self.assert_clean(result)

    def test_validate_equals_form_for_root(self):
        root = self.make_tree(["equals-pack"])
        result = self.run_cli(
            ["validate", "--root=%s" % root, "--min-packs=%d" % 1]
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        count, _layered, _ceiling = self.parse_validated(result)
        self.assertEqual(count, 1)
        self.assert_clean(result)

    def test_repeated_validate_runs_produce_identical_output(self):
        root = self.make_tree(["alpha-pack", "zeta-pack"])
        first = self.validate(root, 2)
        second = self.validate(root, 2)
        third = self.validate(root, 2)
        for result in (first, second, third):
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assert_clean(result)
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(first.stdout, third.stdout)
        self.assertEqual(first.stderr, second.stderr)
        self.assertEqual(
            first.stdout.encode("utf-8"), third.stdout.encode("utf-8")
        )

    def test_catalog_pack_order_is_sorted(self):
        slugs = ["zeta-pack", "alpha-pack", "mid-pack", "beta-pack"]
        root = self.make_tree(self.shuffled_slugs(slugs))
        result = self.validate(root, len(slugs))
        self.assertEqual(result.returncode, 0, result.stderr)
        catalog = json.loads((root / "CATALOG.json").read_text(encoding="utf-8"))
        self.assertEqual(catalog["pack_count"], len(slugs))
        catalog_slugs = [entry["slug"] for entry in catalog["packs"]]
        self.assertEqual(catalog_slugs, sorted(slugs, key=order_key))
        self.assertEqual(catalog_slugs, sorted(catalog_slugs, key=order_key))

    def test_empty_tree_min_zero_exits_zero_with_zero_count(self):
        empty = self.tmp_root / "empty-tree"
        empty.mkdir()
        result = self.validate(empty, 0)
        self.assertEqual(result.returncode, 0, result.stderr)
        count, layered, _ceiling = self.parse_validated(result)
        self.assertEqual(count, 0)
        self.assertEqual(layered, 0)
        self.assert_clean(result)

    def test_empty_tree_min_one_exits_nonzero_readably(self):
        empty = self.tmp_root / "empty-tree"
        empty.mkdir()
        result = self.validate(empty, 1)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("Found only 0 Incoda packs (< min 1)", result.stderr)
        self.assert_clean(result)

    def test_min_packs_above_discovered_exits_nonzero(self):
        slugs = ["alpha-pack", "beta-pack"]
        root = self.make_tree(slugs)
        wanted = len(slugs) + 5
        result = self.validate(root, wanted)
        self.assertEqual(result.returncode, 1)
        self.assertIn(
            "Found only %d Incoda packs (< min %d)" % (len(slugs), wanted),
            result.stderr,
        )
        self.assert_clean(result)


class TestBrokenPackSurface(CliSurfaceBase):
    def test_missing_layer_exits_nonzero_with_readable_error(self):
        root = self.make_tree(["alpha-pack"])
        (root / "alpha-pack" / "layers" / "02-skills.md").unlink()
        result = self.validate(root, 1)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("FAIL:", result.stderr)
        self.assertIn("alpha-pack", result.stderr)
        self.assertIn("02-skills.md", result.stderr)
        self.assert_clean(result)

    def test_missing_layer_names_missing_layer_file(self):
        root = self.make_tree(["alpha-pack"])
        (root / "alpha-pack" / "layers" / "00-persona.md").unlink()
        result = self.validate(root, 1)
        self.assertEqual(result.returncode, 1)
        self.assertIn("00-persona.md", result.stderr)
        self.assert_clean(result)

    def test_missing_manifest_fails_when_min_packs_requires_it(self):
        root = self.make_tree(["alpha-pack", "zeta-pack"])
        (root / "zeta-pack" / "manifest.json").unlink()
        result = self.validate(root, 2)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Found only 1 Incoda packs (< min 2)", result.stderr)
        self.assert_clean(result)

    def test_manifest_less_dir_is_not_discovered_as_pack(self):
        root = self.make_tree(["alpha-pack", "zeta-pack"])
        (root / "zeta-pack" / "manifest.json").unlink()
        result = self.validate(root, 1)
        self.assertEqual(result.returncode, 0, result.stderr)
        count, layered, _ceiling = self.parse_validated(result)
        self.assertEqual(count, 1)
        self.assertEqual(layered, 1)
        self.assert_clean(result)

    def test_repeated_broken_runs_produce_identical_output(self):
        root = self.make_tree(["alpha-pack"])
        (root / "alpha-pack" / "layers" / "03-tools-scripts.md").unlink()
        results = [self.validate(root, 1) for _ in range(3)]
        for result in results:
            self.assertEqual(result.returncode, 1)
            self.assert_clean(result)
        self.assertEqual(results[0].stdout, results[1].stdout)
        self.assertEqual(results[0].stderr, results[1].stderr)
        self.assertEqual(results[1].stderr, results[2].stderr)

    def test_fail_lines_follow_sorted_pack_order(self):
        slugs = ["zeta-pack", "alpha-pack", "mid-pack"]
        root = self.make_tree(self.shuffled_slugs(slugs))
        for slug in slugs:
            (root / slug / "layers" / "01-rules.md").unlink()
        result = self.validate(root, len(slugs))
        self.assertEqual(result.returncode, 1)
        seen = re.findall(r"^FAIL: ([^:\s]+):", result.stderr, flags=re.M)
        self.assertTrue(seen)
        self.assertEqual(set(seen), set(slugs))
        deduped = list(dict.fromkeys(seen))
        self.assertEqual(deduped, sorted(deduped, key=order_key))
        self.assert_clean(result)

    def test_broken_output_has_no_host_paths_or_em_dash(self):
        root = self.make_tree(["alpha-pack", "beta-pack"])
        (root / "beta-pack" / "layers" / "04-exemplars.md").unlink()
        (root / "alpha-pack" / "INCODA.md").unlink()
        result = self.validate(root, 2)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(result.stderr.strip())
        self.assert_clean(result)


class TestArgparseSurface(CliSurfaceBase):
    def test_unknown_top_level_flag_exits_2(self):
        result = self.run_cli(["--definitely-unknown-flag"])
        self.assertEqual(result.returncode, 2)
        self.assert_clean(result)

    def test_unknown_validate_flag_exits_2(self):
        root = self.make_tree(["alpha-pack"])
        result = self.run_cli(
            ["validate", "--root", str(root), "--definitely-unknown-flag"]
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("unrecognized arguments", result.stderr)
        self.assert_clean(result)

    def test_no_subcommand_exits_2(self):
        result = self.run_cli([])
        self.assertEqual(result.returncode, 2)
        self.assertIn("required", result.stderr)
        self.assert_clean(result)

    def test_unknown_subcommand_exits_2(self):
        result = self.run_cli(["definitely-not-a-command"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("definitely-not-a-command", result.stderr)
        self.assert_clean(result)

    def test_top_level_help_exits_zero_and_lists_subcommands(self):
        result = self.run_cli(["--help"])
        self.assertEqual(result.returncode, 0)
        for name in ("validate", "pack", "eval", "climb", "compose-star"):
            self.assertIn(name, result.stdout)
        self.assert_clean(result)

    def test_validate_help_exits_zero_and_lists_flags(self):
        result = self.run_cli(["validate", "--help"])
        self.assertEqual(result.returncode, 0)
        for flag in ("--root", "--min-packs", "--check-catalog", "--fix-hashes"):
            self.assertIn(flag, result.stdout)
        self.assert_clean(result)

    def test_non_integer_min_packs_exits_2(self):
        root = self.make_tree(["alpha-pack"])
        result = self.run_cli(
            ["validate", "--root", str(root), "--min-packs", "notanint"]
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--min-packs", result.stderr)
        self.assert_clean(result)

    def test_negative_min_packs_exits_2_readably(self):
        root = self.make_tree(["alpha-pack"])
        result = self.run_cli(
            ["validate", "--root", str(root), "--min-packs", "-1"]
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--min-packs", result.stderr)
        self.assert_clean(result)

    def test_missing_slug_for_pack_exits_2(self):
        result = self.run_cli(["pack"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("--slug", result.stderr)
        self.assert_clean(result)

    def test_missing_value_for_root_exits_2(self):
        result = self.run_cli(["validate", "--root"])
        self.assertEqual(result.returncode, 2)
        self.assert_clean(result)

    def test_nonexistent_root_exits_2_readably(self):
        # The CLI echoes the caller supplied --root value verbatim, so
        # scrub exactly that supplied argument before the leak check.
        missing = self.tmp_root / "no-such-tree"
        result = self.run_cli(["validate", "--root", str(missing)])
        self.assertEqual(result.returncode, 2)
        self.assertIn("not an existing directory", result.stderr)
        self.assert_clean(result, scrub=(str(missing),))

    def test_root_that_is_a_file_exits_2_readably(self):
        a_file = self.tmp_root / "a-file-not-a-tree"
        a_file.write_text("not a directory\n", encoding="utf-8")
        result = self.run_cli(["validate", "--root", str(a_file)])
        self.assertEqual(result.returncode, 2)
        self.assertIn("not an existing directory", result.stderr)
        self.assert_clean(result, scrub=(str(a_file),))


class TestOtherSubcommandSurface(CliSurfaceBase):
    def test_pack_subcommand_recompiles_synthetic_copy(self):
        root = self.make_tree(["alpha-pack"])
        pack = root / "alpha-pack"
        before = (pack / "INCODA.md").read_bytes()
        result = self.run_cli(
            ["pack", "--slug", "alpha-pack", "--root", str(root)]
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PACKED alpha-pack", result.stdout)
        self.assertEqual((pack / "INCODA.md").read_bytes(), before)
        self.assert_clean(result)
        followup = self.validate(root, 1)
        self.assertEqual(followup.returncode, 0, followup.stderr)

    def test_pack_subcommand_repeat_runs_are_identical(self):
        root = self.make_tree(["alpha-pack"])
        args = ["pack", "--slug", "alpha-pack", "--root", str(root)]
        first = self.run_cli(args)
        second = self.run_cli(args)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(first.stderr, second.stderr)
        self.assert_clean(first)
        self.assert_clean(second)

    def test_subcommand_help_texts_exit_zero(self):
        for cmd in ("pack", "eval", "climb", "compose-star"):
            with self.subTest(cmd=cmd):
                result = self.run_cli([cmd, "--help"])
                self.assertEqual(result.returncode, 0)
                self.assertIn(cmd, result.stdout)
                self.assert_clean(result)


class TestLiveRepoSurface(CliSurfaceBase):
    def test_live_validate_matches_dynamic_discovery(self):
        discovered = FAB.discover_packs(ROOT)
        expected = len(discovered)
        self.assertGreater(expected, 0)
        result = self.run_cli(
            ["validate", "--root", str(ROOT), "--min-packs", "1"]
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        count, layered, ceiling = self.parse_validated(result)
        self.assertEqual(count, expected)
        self.assertLessEqual(layered, count)
        self.assertGreaterEqual(layered, 0)
        self.assertEqual(ceiling, FAB.TOKEN_CEILING)
        self.assert_clean(result)

    def test_live_validate_repeated_runs_are_identical(self):
        args = ["validate", "--root", str(ROOT), "--min-packs", "1"]
        first = self.run_cli(args)
        second = self.run_cli(args)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(first.stderr, second.stderr)
        self.assert_clean(first)
        self.assert_clean(second)


if __name__ == "__main__":
    unittest.main()
