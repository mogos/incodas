"""Determinism, ordering, and zero-orphan tests for incodafab validate.

Hermetic synthetic packs are built in tempfile trees and checked with
the real validator loaded from tools/incodafab.py (discover_packs,
compile_layers_bytes, validate_pack, and the validate CLI). No live
pack count is hardcoded: every expected count, CLI --min-packs value,
and catalog size is derived from discovery in the same run.

Coverage:
- shuffled creation order yields identical sorted discovery, compiled
  bytes, summaries, and CATALOG.json bytes on repeat runs
- orphan detection: manifest-less dirs are excluded from discovery,
  extra non-required layer files are rejected as unexpected, missing
  layers are rejected by name, stale INCODA.md is out of sync
- duplicated slugs: a manifest slug claimed by two dirs, duplicated
  bench task ids, duplicated catalog entries, case-variant slugs
- no real host path and no em dash character leakage in library or
  CLI messages for ordinary failures; a planted synthetic leak is
  reported only as the planted token itself
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import random
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"
EM_DASH = chr(0x2014)
EM_DASH_UTF8 = EM_DASH.encode("utf-8")
SEED = 20240117


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "incodafab_validate_determinism_under_test", TOOL
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FAB = _load_module()
REQUIRED = tuple(FAB.REQUIRED_5_LAYERS)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _layer_texts(slug):
    return {
        "00-persona.md": "Determinism persona for %s fixture packs." % slug,
        "01-rules.md": "Determinism rules: sorted output on every run.",
        "02-skills.md": "Determinism skills: seeded shuffles, exact recompiles.",
        "03-tools-scripts.md": "Determinism tools: real validator helpers only.",
        "04-exemplars.md": "Determinism exemplars: repeat runs stay identical.",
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


def build_pack(
    root,
    slug,
    tier="standard",
    drop_layers=(),
    extra_layers=None,
    layer_overrides=None,
    manifest_overrides=None,
    bench_overrides=None,
):
    """Build a valid synthetic pack whose INCODA.md is the real compile."""
    root = pathlib.Path(root)
    pack = root / slug
    (pack / "layers").mkdir(parents=True)
    (pack / "bench").mkdir(parents=True)
    texts = _layer_texts(slug)
    if layer_overrides:
        texts.update(layer_overrides)
    if extra_layers:
        texts.update(extra_layers)
    for name in drop_layers:
        texts.pop(name, None)
    for name, txt in texts.items():
        (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")
    probe = {"version": "1.0.0", "tier": tier}
    compiled, _names = FAB.compile_layers_bytes(pack, probe)
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Determinism Fixture %s" % slug,
        "version": "1.0.0",
        "tier": tier,
        "domain": "validate_determinism",
        "oracle_kind": "python_exec",
        "token_budget": FAB.TIER_CEILINGS[tier],
        "actual_tokens_est": FAB.est_tokens(compiled.decode("utf-8")),
        "byte0_sha256": _sha(compiled),
        "layers_sha256": _sha(compiled),
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }
    if manifest_overrides:
        manifest.update(manifest_overrides)
    (pack / "INCODA.md").write_bytes(compiled)
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    bench = {split: _bench_tasks(slug, split) for split in ("dev", "unseen")}
    if bench_overrides:
        bench.update(bench_overrides)
    for split, tasks in bench.items():
        (pack / "bench" / ("%s.jsonl" % split)).write_text(
            "".join(json.dumps(t) + "\n" for t in tasks), encoding="utf-8"
        )
    return pack


def rewrite_manifest(pack, reverse_keys=False):
    manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
    if reverse_keys:
        manifest = dict(reversed(list(manifest.items())))
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def order_key(name):
    return (name.casefold(), name)


class DeterminismBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="incodafab_determinism_")
        self.addCleanup(self._tmp.cleanup)
        self.tmp_root = pathlib.Path(self._tmp.name)
        self.real_roots = {
            str(self.tmp_root),
            str(self.tmp_root.resolve()),
            str(ROOT),
            str(ROOT.resolve()),
        }
        home = ""
        try:
            home = str(pathlib.Path.home())
        except (OSError, RuntimeError, ValueError):
            home = ""
        if home and home != "/":
            self.real_roots.add(home)

    def assert_clean(self, combined, scrub=()):
        if isinstance(combined, bytes):
            self.assertNotIn(EM_DASH_UTF8, combined)
            combined = combined.decode("utf-8", errors="ignore")
        for token in scrub:
            combined = combined.replace(token, "")
        self.assertNotIn(EM_DASH, combined)
        for real in self.real_roots:
            self.assertNotIn(real, combined)

    def validate_twice(self, pack):
        errs1, summary1 = FAB.validate_pack(pathlib.Path(pack))
        errs2, summary2 = FAB.validate_pack(pathlib.Path(pack))
        self.assertIsInstance(errs1, list)
        self.assertEqual(errs1, errs2)
        self.assertEqual(summary1, summary2)
        self.assertEqual(sorted(errs1), sorted(errs2))
        blob1 = json.dumps(
            {"errs": errs1, "summary": summary1}, sort_keys=True
        ).encode("utf-8")
        blob2 = json.dumps(
            {"errs": errs2, "summary": summary2}, sort_keys=True
        ).encode("utf-8")
        self.assertEqual(blob1, blob2)
        return errs1, summary1

    def assert_rejected_twice(self, pack, needle=None, scrub=()):
        errs, summary = self.validate_twice(pack)
        self.assertTrue(errs, "expected rejection")
        if needle is not None:
            self.assertTrue(
                any(needle in e for e in errs), "expected %r in %r" % (needle, errs)
            )
        self.assert_clean("\n".join(errs) + json.dumps(summary, sort_keys=True), scrub)
        return errs, summary

    def assert_accepted_twice(self, pack):
        errs, summary = self.validate_twice(pack)
        self.assertEqual(errs, [])
        self.assertTrue(summary)
        self.assert_clean(json.dumps(summary, sort_keys=True))
        return summary

    def run_cli(self, root, extra=()):
        root = pathlib.Path(root)
        discovered = FAB.discover_packs(root)
        cmd = [
            sys.executable,
            str(TOOL),
            "validate",
            "--root",
            str(root),
            "--min-packs",
            str(len(discovered)),
        ]
        cmd.extend(extra)
        return subprocess.run(
            cmd, cwd=str(self.tmp_root), capture_output=True, text=True, timeout=60
        )


class TestDynamicDiscoveryDeterminism(DeterminismBase):
    def test_dynamic_counts_and_sorted_discovery_without_hardcoding(self):
        rng = random.Random(SEED)
        for count in (0, 1, 2, 5):
            with self.subTest(count=count):
                root = self.tmp_root / ("dyn-%d" % count)
                root.mkdir(parents=True)
                slugs = ["dyn-%02d-pack" % i for i in range(count)]
                creation = list(slugs)
                rng.shuffle(creation)
                for slug in creation:
                    build_pack(root, slug)
                expected = sorted(slugs, key=order_key)
                first = [p.name for p in FAB.discover_packs(root)]
                second = [p.name for p in FAB.discover_packs(root)]
                self.assertEqual(first, expected)
                self.assertEqual(first, second)
                self.assertEqual(len(first), count)
                self.assertEqual(first, sorted(first, key=order_key))

    def test_missing_file_and_junk_roots_yield_empty_discovery(self):
        self.assertEqual(FAB.discover_packs(self.tmp_root / "no-such-root"), [])
        plain = self.tmp_root / "plain-file"
        plain.write_text("not a directory\n", encoding="utf-8")
        self.assertEqual(FAB.discover_packs(plain), [])

    def test_shuffled_creation_yields_identical_compile_and_catalog(self):
        slugs = ["gamma-pack", "alpha-pack", "beta-pack"]
        tiers = {slug: "standard" for slug in slugs}
        rng = random.Random(SEED + 1)
        shuffled = list(slugs)
        rng.shuffle(shuffled)
        orders = [list(slugs), list(reversed(slugs)), shuffled]
        catalogs = []
        for idx, order in enumerate(orders):
            root = self.tmp_root / ("order-%d" % idx)
            root.mkdir(parents=True)
            for slug in order:
                build_pack(root, slug, tier=tiers[slug])
            discovered = [p.name for p in FAB.discover_packs(root)]
            self.assertEqual(discovered, sorted(slugs, key=order_key))
            proc = self.run_cli(root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assert_clean(proc.stdout + proc.stderr)
            catalogs.append((root / "CATALOG.json").read_bytes())
        self.assertEqual(catalogs[0], catalogs[1])
        self.assertEqual(catalogs[0], catalogs[2])
        catalog = json.loads(catalogs[0].decode("utf-8"))
        self.assertEqual(catalog["pack_count"], len(slugs))
        self.assertEqual(
            [e["slug"] for e in catalog["packs"]], sorted(slugs, key=order_key)
        )
        self.assert_clean(catalogs[0])

    def test_case_variant_slug_ordering_is_stable(self):
        root = self.tmp_root / "casefold-root"
        root.mkdir(parents=True)
        slugs = ["Dup-pack", "dup-pack", "Alpha-pack"]
        for slug in reversed(slugs):
            build_pack(root, slug, tier="micro")
        expected = sorted(slugs, key=order_key)
        first = [p.name for p in FAB.discover_packs(root)]
        second = [p.name for p in FAB.discover_packs(root)]
        self.assertEqual(first, expected)
        self.assertEqual(first, second)
        self.assertEqual(len(set(first)), len(first))
        for slug in slugs:
            with self.subTest(slug=slug):
                self.assert_accepted_twice(root / slug)


class TestOrphanAndMissingDetection(DeterminismBase):
    def test_manifest_less_orphan_is_excluded_and_reported_directly(self):
        root = self.tmp_root / "orphan-root"
        root.mkdir(parents=True)
        valid = build_pack(root, "real-pack")
        orphan = root / "orphan-pack"
        (orphan / "layers").mkdir(parents=True)
        (orphan / "INCODA.md").write_text("orphan body\n", encoding="utf-8")
        (root / "empty-dir").mkdir()
        stray = root / "stray.txt"
        stray.write_text("stray file\n", encoding="utf-8")
        discovered = [p.name for p in FAB.discover_packs(root)]
        self.assertEqual(discovered, ["real-pack"])
        errs, summary = self.validate_twice(orphan)
        self.assertTrue(any("missing manifest.json" in e for e in errs))
        self.assertEqual(summary, {})
        self.assert_clean("\n".join(errs))
        proc = self.run_cli(root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        catalog = json.loads((root / "CATALOG.json").read_text(encoding="utf-8"))
        slugs = [e["slug"] for e in catalog["packs"]]
        self.assertEqual(slugs, discovered)
        self.assertNotIn("orphan-pack", slugs)
        self.assert_accepted_twice(valid)

    def test_manifest_without_incoda_is_discovered_but_rejected(self):
        root = self.tmp_root / "no-incoda-root"
        pack = build_pack(root, "headless-pack")
        (pack / "INCODA.md").unlink()
        discovered = [p.name for p in FAB.discover_packs(root)]
        self.assertEqual(discovered, ["headless-pack"])
        errs, summary = self.validate_twice(pack)
        self.assertTrue(any("missing INCODA.md" in e for e in errs))
        self.assertEqual(summary, {})
        self.assert_clean("\n".join(errs))

    def test_each_missing_required_layer_is_named_and_deterministic(self):
        for idx, missing in enumerate(REQUIRED):
            with self.subTest(missing=missing):
                root = self.tmp_root / ("missing-%d" % idx)
                pack = build_pack(root, "missing-pack", drop_layers=(missing,))
                self.assertNotIn(missing, sorted(p.name for p in (pack / "layers").glob("*.md")))
                errs, _summary = self.assert_rejected_twice(
                    pack, needle="missing required 5-layer files"
                )
                self.assertTrue(any(missing in e for e in errs), errs)
                discovered = [p.name for p in FAB.discover_packs(root)]
                self.assertEqual(discovered, ["missing-pack"])

    def test_empty_layers_dir_reports_all_required_layers(self):
        root = self.tmp_root / "empty-layers-root"
        pack = build_pack(root, "empty-layers-pack", drop_layers=REQUIRED)
        self.assertEqual(sorted(p.name for p in (pack / "layers").glob("*.md")), [])
        errs, _summary = self.assert_rejected_twice(
            pack, needle="missing required 5-layer files"
        )
        joined = "\n".join(errs)
        for name in REQUIRED:
            self.assertIn(name, joined)

    def test_orphan_extra_layer_compiled_in_is_rejected(self):
        root = self.tmp_root / "extra-root"
        pack = build_pack(
            root,
            "extra-pack",
            extra_layers={"05-orphan.md": "Orphan layer text for extra checks."},
        )
        errs, _summary = self.assert_rejected_twice(
            pack, needle="unexpected extra files"
        )
        self.assertTrue(any("05-orphan.md" in e for e in errs), errs)

    def test_orphan_layer_added_after_compile_desyncs_incoda(self):
        root = self.tmp_root / "desync-root"
        pack = build_pack(root, "desync-pack")
        (pack / "layers" / "05-orphan.md").write_text(
            "Late orphan layer never compiled in.\n", encoding="utf-8"
        )
        errs, _summary = self.assert_rejected_twice(
            pack, needle="unexpected extra files"
        )
        self.assertTrue(any("out of sync with layers/" in e for e in errs), errs)
        self.assertTrue(any("layers_sha256 mismatch" in e for e in errs), errs)

    def test_non_markdown_strays_do_not_change_compilation(self):
        root = self.tmp_root / "stray-root"
        pack = build_pack(root, "stray-pack")
        before, names_before = FAB.compile_layers_bytes(
            pack, {"version": "1.0.0", "tier": "standard"}
        )
        (pack / "layers" / "notes.txt").write_text("stray notes\n", encoding="utf-8")
        (pack / "layers" / "scratch.md.bak").write_text("backup\n", encoding="utf-8")
        after, names_after = FAB.compile_layers_bytes(
            pack, {"version": "1.0.0", "tier": "standard"}
        )
        self.assertEqual(before, after)
        self.assertEqual(names_before, names_after)
        self.assertEqual(tuple(names_after), REQUIRED)
        self.assert_accepted_twice(pack)


class TestDuplicatedSlugDetection(DeterminismBase):
    def test_two_dirs_claiming_one_manifest_slug(self):
        root = self.tmp_root / "dup-slug-root"
        alpha = build_pack(root, "alpha-pack")
        beta = build_pack(
            root, "beta-pack", manifest_overrides={"slug": "alpha-pack"}
        )
        self.assert_accepted_twice(alpha)
        errs, _summary = self.assert_rejected_twice(beta, needle="manifest slug")
        self.assertTrue(any("alpha-pack" in e for e in errs), errs)
        discovered = [p.name for p in FAB.discover_packs(root)]
        self.assertEqual(discovered, sorted(["alpha-pack", "beta-pack"], key=order_key))
        outputs = []
        for _run in range(2):
            proc = self.run_cli(root)
            self.assertEqual(proc.returncode, 1, proc.stdout)
            self.assertEqual(proc.stdout, "")
            outputs.append((proc.stdout, proc.stderr, proc.returncode))
            self.assert_clean(proc.stderr)
        self.assertEqual(outputs[0], outputs[1])
        self.assertIn("manifest slug", outputs[0][1])
        catalog = json.loads((root / "CATALOG.json").read_text(encoding="utf-8"))
        catalog_slugs = [e["slug"] for e in catalog["packs"]]
        self.assertEqual(catalog_slugs, discovered)
        self.assertEqual(len(set(catalog_slugs)), len(catalog_slugs))

    def test_duplicated_bench_task_ids_are_rejected_deterministically(self):
        root = self.tmp_root / "dup-bench-root"
        slug = "dup-bench-pack"
        tasks = _bench_tasks(slug, "dev")
        tasks[1] = dict(tasks[1], id=tasks[0]["id"])
        pack = build_pack(root, slug, bench_overrides={"dev": tasks})
        errs, _summary = self.assert_rejected_twice(pack, needle="missing/dup id")
        self.assertTrue(errs)

    def test_duplicated_catalog_entry_makes_check_catalog_stale(self):
        root = self.tmp_root / "dup-catalog-root"
        build_pack(root, "catalog-pack")
        proc = self.run_cli(root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        catalog_path = root / "CATALOG.json"
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        tampered = dict(catalog)
        tampered["packs"] = list(catalog["packs"]) + [dict(catalog["packs"][0])]
        tampered["pack_count"] = len(tampered["packs"])
        self.assertEqual(
            [e["slug"] for e in tampered["packs"]].count("catalog-pack"), 2
        )
        catalog_path.write_text(json.dumps(tampered, indent=2) + "\n", encoding="utf-8")
        tampered_bytes = catalog_path.read_bytes()
        outputs = []
        for _run in range(2):
            proc = self.run_cli(root, extra=("--check-catalog",))
            self.assertEqual(proc.returncode, 1, proc.stdout)
            outputs.append((proc.stdout, proc.stderr, proc.returncode))
            self.assertEqual(catalog_path.read_bytes(), tampered_bytes)
            self.assert_clean(proc.stdout + proc.stderr)
        self.assertEqual(outputs[0], outputs[1])
        self.assertIn("CATALOG.json is stale", outputs[0][1])


class TestCompileDeterminismInvariants(DeterminismBase):
    def test_compile_is_repeatable_and_ordered(self):
        root = self.tmp_root / "compile-root"
        pack = build_pack(root, "compile-pack")
        probe = {"version": "1.0.0", "tier": "standard", "ignored": "extra"}
        compiled1, names1 = FAB.compile_layers_bytes(pack, probe)
        compiled2, names2 = FAB.compile_layers_bytes(pack, probe)
        self.assertEqual(compiled1, compiled2)
        self.assertEqual(names1, names2)
        self.assertEqual(tuple(names1), REQUIRED)
        self.assertEqual(compiled1, (pack / "INCODA.md").read_bytes())
        text = compiled1.decode("utf-8")
        markers = ["<!-- LAYER: %s -->" % name for name in REQUIRED]
        positions = [text.index(m) for m in markers]
        self.assertEqual(positions, sorted(positions))
        for marker in markers:
            self.assertEqual(text.count(marker), 1)

    def test_compile_ignores_manifest_key_order_and_extra_keys(self):
        root = self.tmp_root / "compile-keys-root"
        pack = build_pack(root, "keys-pack")
        forward = {"version": "1.0.0", "tier": "standard", "title": "T", "slug": "x"}
        backward = dict(reversed(list(forward.items())))
        compiled_f, _n1 = FAB.compile_layers_bytes(pack, forward)
        compiled_b, _n2 = FAB.compile_layers_bytes(pack, backward)
        self.assertEqual(compiled_f, compiled_b)

    def test_compile_normalizes_crlf_and_trailing_blank_lines(self):
        compiled_pair = []
        for idx, variant in enumerate(("lf", "crlf")):
            root = self.tmp_root / ("variant-%d" % idx)
            pack = build_pack(root, "variant-pack")
            if variant == "crlf":
                target = pack / "layers" / "01-rules.md"
                body = target.read_text(encoding="utf-8").rstrip("\n")
                target.write_bytes((body + "\r\n\r\n").encode("utf-8"))
            compiled, _names = FAB.compile_layers_bytes(
                pack, {"version": "1.0.0", "tier": "standard"}
            )
            compiled_pair.append(compiled)
        self.assertEqual(compiled_pair[0], compiled_pair[1])

    def test_single_layer_mutation_changes_compiled_hash(self):
        root = self.tmp_root / "mutate-root"
        pack = build_pack(root, "mutate-pack")
        probe = {"version": "1.0.0", "tier": "standard"}
        original, _names = FAB.compile_layers_bytes(pack, probe)
        target = pack / "layers" / "02-skills.md"
        target.write_text(
            target.read_text(encoding="utf-8") + "Mutated sentence.\n", encoding="utf-8"
        )
        mutated, _names2 = FAB.compile_layers_bytes(pack, probe)
        self.assertNotEqual(original, mutated)
        self.assertNotEqual(_sha(original), _sha(mutated))

    def test_manifest_key_reorder_still_validates_identically(self):
        root = self.tmp_root / "manifest-order-root"
        pack = build_pack(root, "manifest-order-pack")
        summary_before = self.assert_accepted_twice(pack)
        rewrite_manifest(pack, reverse_keys=True)
        summary_after = self.assert_accepted_twice(pack)
        self.assertEqual(summary_before, summary_after)


class TestLeakageRulesInMessages(DeterminismBase):
    def test_planted_em_dash_is_named_without_emitting_character(self):
        root = self.tmp_root / "emdash-root"
        texts = {"01-rules.md": "Rule with forbidden separator " + EM_DASH + " inside."}
        pack = build_pack(root, "emdash-pack", layer_overrides=texts)
        self.assertIn(EM_DASH_UTF8, (pack / "INCODA.md").read_bytes())
        errs, _summary = self.validate_twice(pack)
        self.assertTrue(errs)
        self.assertTrue(any("U+2014" in e for e in errs), errs)
        self.assert_clean("\n".join(errs))

    def test_planted_synthetic_host_path_reports_only_that_token(self):
        root = self.tmp_root / "hostleak-root"
        planted = "/home/fixtureuser/secret/notes.txt"
        texts = {"02-skills.md": "Fixture probe mentions %s plainly." % planted}
        pack = build_pack(root, "hostleak-pack", layer_overrides=texts)
        errs, _summary = self.validate_twice(pack)
        self.assertTrue(errs)
        self.assertTrue(
            any("host-specific leaked path" in e for e in errs), errs
        )
        scrub = (planted, "/home/fixtureuser/")
        self.assert_clean("\n".join(errs), scrub=scrub)

    def test_em_dash_in_manifest_is_named_without_character(self):
        root = self.tmp_root / "manifest-dash-root"
        pack = build_pack(root, "manifest-dash-pack")
        manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
        manifest["title"] = "Title with separator " + EM_DASH + " inside"
        (pack / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        errs, _summary = self.validate_twice(pack)
        self.assertTrue(any("U+2014" in e for e in errs), errs)
        self.assert_clean("\n".join(errs))

    def test_cli_failure_output_is_repeatable_and_clean(self):
        root = self.tmp_root / "cli-fail-root"
        build_pack(root, "cli-fail-pack", drop_layers=("04-exemplars.md",))
        discovered = FAB.discover_packs(root)
        self.assertEqual(len(discovered), 1)
        outputs = []
        for _run in range(2):
            proc = self.run_cli(root)
            self.assertEqual(proc.returncode, 1)
            outputs.append((proc.stdout, proc.stderr, proc.returncode))
            self.assert_clean(proc.stdout + proc.stderr)
        self.assertEqual(outputs[0], outputs[1])
        self.assertIn("missing required 5-layer files", outputs[0][1])
        self.assertIn("04-exemplars.md", outputs[0][1])


class TestCliDeterminism(DeterminismBase):
    def test_successful_cli_runs_are_byte_identical(self):
        root = self.tmp_root / "cli-ok-root"
        root.mkdir(parents=True)
        rng = random.Random(SEED + 7)
        slugs = ["cli-%02d-pack" % i for i in range(3)]
        creation = list(slugs)
        rng.shuffle(creation)
        for slug in creation:
            build_pack(root, slug)
        discovered = [p.name for p in FAB.discover_packs(root)]
        self.assertEqual(discovered, sorted(slugs, key=order_key))
        outputs = []
        catalogs = []
        for _run in range(2):
            proc = self.run_cli(root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            outputs.append((proc.stdout, proc.stderr, proc.returncode))
            catalogs.append((root / "CATALOG.json").read_bytes())
            self.assert_clean(proc.stdout + proc.stderr)
            self.assert_clean(catalogs[-1])
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(catalogs[0], catalogs[1])
        self.assertIn("VALIDATED %d Incoda packs" % len(discovered), outputs[0][0])
        catalog = json.loads(catalogs[0].decode("utf-8"))
        self.assertEqual(catalog["pack_count"], len(discovered))
        self.assertEqual([e["slug"] for e in catalog["packs"]], discovered)


if __name__ == "__main__":
    unittest.main()
