"""Adversarial property tests for IncodaFab compose and compile helpers.

Hermetic stdlib unittest suite using tempfile trees and seeded
random.Random. Only the real public API of tools/incodafab.py is used:
compile_layers_bytes(pack_dir, man), discover_packs(root),
validate_pack(pack_dir), est_tokens(text), REQUIRED_5_LAYERS,
TIER_CEILINGS and TOKEN_CEILING. No signature is invented here.

Pinned behaviour (verified against the shipped module):
- compile_layers_bytes returns (compiled_bytes, names) where names are
  the layers/*.md files sorted by name; it strips and NFC-normalizes
  each layer body and joins them under per-layer markers.
- compile_layers_bytes itself does not raise for a missing layer; it
  simply omits it. validate_pack is the surface that reports a missing
  required layer with a clear, slug-prefixed error.
- discover_packs returns manifest-bearing top-level dirs, sorted.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import pathlib
import random
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"
EM_DASH = chr(8212)

_spec = importlib.util.spec_from_file_location("incodafab_compose_under_test", TOOL)
assert _spec is not None and _spec.loader is not None
fab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fab)

EXPECTED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)

BASE_TEXTS = {
    "00-persona.md": "Synthetic persona body for compose checks.",
    "01-rules.md": "Synthetic rules body: deterministic bytes only.",
    "02-skills.md": "Synthetic skills body: seeded property generation.",
    "03-tools-scripts.md": "Synthetic tools body: real compile helper only.",
    "04-exemplars.md": "Synthetic exemplars body: round trip stays stable.",
}


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_pack(root, slug="adv-pack", texts=None, creation_order=None,
               tier="micro", extra_files=None):
    """Build a pack in a tempfile tree; INCODA.md is the real compile."""
    root = pathlib.Path(root)
    pack = root / slug
    layers_dir = pack / "layers"
    bench_dir = pack / "bench"
    layers_dir.mkdir(parents=True)
    bench_dir.mkdir(parents=True)
    body = dict(BASE_TEXTS)
    if texts:
        body.update(texts)
    order = list(creation_order) if creation_order else list(body.keys())
    for name in order:
        if name not in body:
            continue
        text = body[name]
        (layers_dir / name).write_text(text + "\n" if text else "\n",
                                        encoding="utf-8")
    if extra_files:
        for rel, content in extra_files.items():
            target = pack / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                target.write_bytes(content)
            else:
                target.write_text(content, encoding="utf-8")
    man = {"version": "1.0.0", "tier": tier}
    compiled, _names = fab.compile_layers_bytes(pack, man)
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Adversarial Fixture Pack",
        "version": "1.0.0",
        "tier": tier,
        "token_budget": fab.TIER_CEILINGS[tier],
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
        "byte0_sha256": sha256_hex(compiled),
        "layers_sha256": sha256_hex(compiled),
        "actual_tokens_est": fab.est_tokens(compiled.decode("utf-8")),
    }
    (pack / "INCODA.md").write_bytes(compiled)
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    for split in ("dev", "unseen"):
        tasks = [
            {"id": f"{split}-01", "prompt": "Write a tiny helper task one.",
             "oracle_kind": "python_exec"},
            {"id": f"{split}-02", "prompt": "Write a tiny helper task two.",
             "oracle_kind": "python_exec"},
        ]
        (bench_dir / f"{split}.jsonl").write_text(
            "".join(json.dumps(t) + "\n" for t in tasks), encoding="utf-8")
    return pack, manifest


def recompile_and_refresh(pack, slug, manifest, tier="micro"):
    """Recompile after a layer mutation and refresh hash fields."""
    compiled, names = fab.compile_layers_bytes(
        pack, {"version": "1.0.0", "tier": tier})
    (pack / "INCODA.md").write_bytes(compiled)
    manifest["byte0_sha256"] = sha256_hex(compiled)
    manifest["layers_sha256"] = sha256_hex(compiled)
    manifest["actual_tokens_est"] = fab.est_tokens(compiled.decode("utf-8"))
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return compiled, names


class ComposeCompileBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="fab_adv_")
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def assert_no_host_leak(self, combined):
        if isinstance(combined, bytes):
            combined = combined.decode("utf-8", errors="ignore")
        self.assertNotIn(EM_DASH, combined)
        self.assertNotIn(str(self.root), combined)
        self.assertNotIn(str(ROOT), combined)
        self.assertNotIn("/data/", combined)

    def assert_valid(self, pack):
        errs, summary = fab.validate_pack(pack)
        self.assertEqual(errs, [])
        self.assertTrue(summary)
        self.assert_no_host_leak("\n".join(errs))
        return summary


class TestDeterministicCompose(ComposeCompileBase):
    def test_compiled_output_byte_identical_across_repeated_calls(self):
        pack, _m = build_pack(self.root)
        man = {"version": "1.0.0", "tier": "micro"}
        first, names1 = fab.compile_layers_bytes(pack, man)
        for _ in range(5):
            again, names2 = fab.compile_layers_bytes(pack, man)
            self.assertEqual(again, first)
            self.assertEqual(names2, names1)
            self.assertEqual(sha256_hex(again), sha256_hex(first))

    def test_seeded_repeated_compiles_stay_identical_after_rewrite(self):
        rng = random.Random(1234)
        pack, _m = build_pack(self.root)
        man = {"version": "1.0.0", "tier": "micro"}
        baseline, _ = fab.compile_layers_bytes(pack, man)
        for _round in range(10):
            name = rng.choice(list(EXPECTED_LAYERS))
            body = (pack / "layers" / name).read_text(encoding="utf-8")
            (pack / "layers" / name).write_text(body, encoding="utf-8")
            compiled, names = fab.compile_layers_bytes(pack, man)
            self.assertEqual(compiled, baseline)
            self.assertEqual(tuple(names), EXPECTED_LAYERS)

    def test_compile_does_not_mutate_manifest_argument(self):
        pack, _m = build_pack(self.root)
        man = {"version": "9.9.9", "tier": "standard", "nested": {"a": [1, 2]}}
        snapshot = copy.deepcopy(man)
        fab.compile_layers_bytes(pack, man)
        self.assertEqual(man, snapshot)

    def test_header_uses_slug_version_tier_and_pinned_defaults(self):
        pack, _m = build_pack(self.root)
        explicit, _ = fab.compile_layers_bytes(
            pack, {"version": "1.2.3", "tier": "standard"})
        first_line = explicit.decode("utf-8").splitlines()[0]
        self.assertTrue(first_line.startswith(
            "[INCODA-PREFIX: adv-pack | v1.2.3 | tier=standard"))
        defaulted, _ = fab.compile_layers_bytes(pack, {})
        self.assertTrue(defaulted.decode("utf-8").splitlines()[0].startswith(
            "[INCODA-PREFIX: adv-pack | v2.0.0 | tier=full"))


class TestLayerOrder(ComposeCompileBase):
    def test_canonical_order_despite_reverse_creation(self):
        pack, _m = build_pack(
            self.root, creation_order=list(reversed(EXPECTED_LAYERS)))
        _c, names = fab.compile_layers_bytes(
            pack, {"version": "1.0.0", "tier": "micro"})
        self.assertEqual(tuple(names), EXPECTED_LAYERS)
        self.assertEqual(tuple(fab.REQUIRED_5_LAYERS), EXPECTED_LAYERS)

    def test_canonical_order_under_seeded_shuffled_creation(self):
        rng = random.Random(20240117)
        for trial in range(6):
            order = list(EXPECTED_LAYERS)
            rng.shuffle(order)
            case_root = self.root / f"trial-{trial}"
            case_root.mkdir()
            pack, _m = build_pack(case_root, creation_order=order)
            _c, names = fab.compile_layers_bytes(
                pack, {"version": "1.0.0", "tier": "micro"})
            self.assertEqual(tuple(names), EXPECTED_LAYERS)
            self.assert_valid(pack)

    def test_layer_markers_appear_in_strictly_increasing_order(self):
        pack, _m = build_pack(self.root)
        compiled, _n = fab.compile_layers_bytes(
            pack, {"version": "1.0.0", "tier": "micro"})
        text = compiled.decode("utf-8")
        positions = [text.index(f"<!-- LAYER: {n} -->")
                     for n in EXPECTED_LAYERS]
        for earlier, later in zip(positions, positions[1:]):
            self.assertLess(earlier, later)
        for name in EXPECTED_LAYERS:
            self.assertEqual(text.count(f"<!-- LAYER: {name} -->"), 1)
        self.assertEqual(text.splitlines()[-1], "[INCODA-END]")

    def test_discover_packs_sorted_regardless_of_creation_order(self):
        rng = random.Random(99)
        slugs = ["zeta-pack", "alpha-pack", "mid-pack"]
        rng.shuffle(slugs)
        for slug in slugs:
            build_pack(self.root, slug=slug)
        found = [p.name for p in fab.discover_packs(self.root)]
        self.assertEqual(found, sorted(slugs))

    def test_discover_excludes_manifestless_skip_and_dot_dirs(self):
        build_pack(self.root, slug="real-pack")
        (self.root / "manifestless").mkdir()
        (self.root / ".hidden").mkdir()
        (self.root / ".hidden" / "manifest.json").write_text("{}\n")
        tools = self.root / "tools"
        tools.mkdir()
        (tools / "manifest.json").write_text("{}\n")
        found = [p.name for p in fab.discover_packs(self.root)]
        self.assertEqual(found, ["real-pack"])

    def test_discover_missing_root_returns_empty_list(self):
        self.assertEqual(fab.discover_packs(self.root / "does-not-exist"), [])
        self.assertEqual(fab.discover_packs(None), [])


class TestMissingEmptyDuplicateLayers(ComposeCompileBase):
    def test_missing_layer_compile_omits_and_validate_reports_clearly(self):
        for missing in EXPECTED_LAYERS:
            with self.subTest(missing=missing):
                case = self.root / f"miss-{missing}"
                case.mkdir()
                pack, manifest = build_pack(case)
                (pack / "layers" / missing).unlink()
                compiled, names = recompile_and_refresh(
                    pack, "adv-pack", manifest)
                self.assertNotIn(missing, names)
                self.assertEqual(len(names), 4)
                self.assertNotIn(f"<!-- LAYER: {missing} -->",
                                   compiled.decode("utf-8"))
                errs, _s = fab.validate_pack(pack)
                self.assertTrue(
                    any("missing required 5-layer" in e and missing in e
                        for e in errs),
                    f"clear missing-layer error absent: {errs}")
                self.assert_no_host_leak("\n".join(errs))

    def test_missing_layers_dir_compile_is_header_only_without_crash(self):
        pack = self.root / "bare-pack"
        pack.mkdir()
        compiled, names = fab.compile_layers_bytes(
            pack, {"version": "1.0.0", "tier": "micro"})
        self.assertEqual(names, [])
        text = compiled.decode("utf-8")
        self.assertTrue(text.startswith("[INCODA-PREFIX: bare-pack"))
        self.assertEqual(text.splitlines()[-1], "[INCODA-END]")
        again, names2 = fab.compile_layers_bytes(
            pack, {"version": "1.0.0", "tier": "micro"})
        self.assertEqual((again, names2), (compiled, names))

    def test_empty_layer_marker_present_and_pack_validates(self):
        pack, manifest = build_pack(
            self.root, texts={"02-skills.md": ""})
        compiled, names = fab.compile_layers_bytes(
            pack, {"version": "1.0.0", "tier": "micro"})
        self.assertEqual(tuple(names), EXPECTED_LAYERS)
        self.assertIn("<!-- LAYER: 02-skills.md -->",
                      compiled.decode("utf-8"))
        self.assert_valid(pack)
        self.assertEqual(manifest["layers_sha256"], sha256_hex(compiled))

    def test_all_layers_empty_compile_is_deterministic(self):
        texts = {name: "" for name in EXPECTED_LAYERS}
        pack, _m = build_pack(self.root, texts=texts)
        first, names = fab.compile_layers_bytes(
            pack, {"version": "1.0.0", "tier": "micro"})
        second, _ = fab.compile_layers_bytes(
            pack, {"version": "1.0.0", "tier": "micro"})
        self.assertEqual(first, second)
        self.assertEqual(tuple(names), EXPECTED_LAYERS)
        self.assertEqual(first.decode("utf-8").count("<!-- LAYER:"), 5)

    def test_duplicate_overwrite_last_write_wins_once(self):
        pack, manifest = build_pack(self.root)
        layer = pack / "layers" / "00-persona.md"
        layer.write_text("first draft body\n", encoding="utf-8")
        layer.write_text("second draft wins\n", encoding="utf-8")
        compiled, names = recompile_and_refresh(pack, "adv-pack", manifest)
        self.assertEqual(names.count("00-persona.md"), 1)
        self.assertEqual(tuple(names), EXPECTED_LAYERS)
        text = compiled.decode("utf-8")
        self.assertIn("second draft wins", text)
        self.assertNotIn("first draft body", text)
        self.assert_valid(pack)

    def test_duplicate_identical_rewrite_is_byte_identical(self):
        pack, _m = build_pack(self.root)
        man = {"version": "1.0.0", "tier": "micro"}
        before, _ = fab.compile_layers_bytes(pack, man)
        layer = pack / "layers" / "01-rules.md"
        original = layer.read_bytes()
        layer.write_bytes(original)
        layer.write_bytes(original)
        after, names = fab.compile_layers_bytes(pack, man)
        self.assertEqual(after, before)
        self.assertEqual(names.count("01-rules.md"), 1)

    def test_extra_layer_sorted_into_compile_and_rejected_by_validate(self):
        pack, manifest = build_pack(self.root)
        (pack / "layers" / "05-extra.md").write_text(
            "extra body\n", encoding="utf-8")
        compiled, names = recompile_and_refresh(pack, "adv-pack", manifest)
        self.assertEqual(names[-1], "05-extra.md")
        self.assertEqual(tuple(names[:5]), EXPECTED_LAYERS)
        self.assertIn("extra body", compiled.decode("utf-8"))
        errs, _s = fab.validate_pack(pack)
        self.assertTrue(any("unexpected extra" in e and "05-extra.md" in e
                            for e in errs), errs)
        self.assert_no_host_leak("\n".join(errs))

    def test_non_markdown_files_in_layers_are_ignored(self):
        pack, _m = build_pack(self.root, extra_files={
            "layers/notes.txt": "not a layer\n",
            "layers/README": "no extension\n",
        })
        compiled, names = fab.compile_layers_bytes(
            pack, {"version": "1.0.0", "tier": "micro"})
        self.assertEqual(tuple(names), EXPECTED_LAYERS)
        self.assert_valid(pack)

    def test_crlf_and_surrounding_whitespace_normalized(self):
        pack, manifest = build_pack(self.root)
        (pack / "layers" / "00-persona.md").write_bytes(
            b"\r\n  spaced persona line\r\nsecond line\r\n\r\n")
        compiled, _n = recompile_and_refresh(pack, "adv-pack", manifest)
        self.assertNotIn(b"\r", compiled)
        self.assertIn("spaced persona line", compiled.decode("utf-8"))
        self.assert_valid(pack)


class TestTokenEstimateMonotonicity(ComposeCompileBase):
    def test_est_tokens_exact_pinned_boundaries(self):
        self.assertEqual(fab.TIER_CEILINGS,
                         {"micro": 2500, "standard": 8000, "full": 15000})
        self.assertEqual(fab.TOKEN_CEILING, 15000)
        self.assertEqual(fab.est_tokens(""), 1)
        self.assertEqual(fab.est_tokens("a"), 1)
        self.assertEqual(fab.est_tokens("a" * 4), 1)
        self.assertEqual(fab.est_tokens("a" * 5), 2)
        self.assertEqual(fab.est_tokens("a" * 8), 2)
        self.assertEqual(fab.est_tokens("a" * 9), 3)

    def test_est_tokens_non_decreasing_as_text_grows_seeded(self):
        rng = random.Random(4242)
        alphabet = "abz09 \u00e9\u4e2d\u20ac"
        for _ in range(60):
            text = "".join(rng.choice(alphabet)
                           for _ in range(rng.randint(0, 200)))
            expected = max(1, (len(text.encode("utf-8")) + 3) // 4)
            self.assertEqual(fab.est_tokens(text), expected)
            cursor = text
            previous = fab.est_tokens(cursor)
            for _step in range(5):
                cursor += rng.choice(alphabet)
                current = fab.est_tokens(cursor)
                self.assertGreaterEqual(current, previous)
                previous = current

    def test_compiled_token_estimate_grows_with_layer_content(self):
        pack, manifest = build_pack(self.root)
        compiled, _n = fab.compile_layers_bytes(
            pack, {"version": "1.0.0", "tier": "micro"})
        previous = fab.est_tokens(compiled.decode("utf-8"))
        initial = previous
        layer = pack / "layers" / "04-exemplars.md"
        base_body = layer.read_text(encoding="utf-8").rstrip("\n")
        for size in (4, 40, 400, 4000):
            layer.write_text(base_body + ("x" * size) + "\n",
                             encoding="utf-8")
            compiled, _n = fab.compile_layers_bytes(
                pack, {"version": "1.0.0", "tier": "micro"})
            current = fab.est_tokens(compiled.decode("utf-8"))
            self.assertGreaterEqual(current, previous)
            previous = current
        self.assertGreater(previous, initial)

    def test_token_estimate_counts_multibyte_utf8(self):
        one = fab.est_tokens("\u00e9")  # 2 UTF-8 bytes, still 1 token floor
        self.assertEqual(one, 1)
        self.assertEqual(fab.est_tokens("\u00e9" * 4), 2)   # 8 bytes
        self.assertEqual(fab.est_tokens("\u4e2d" * 4), 3)   # 12 bytes
        base = fab.est_tokens("abcd")
        self.assertLessEqual(base, fab.est_tokens("\u4e2d\u4e2d\u4e2d\u4e2d"))


class TestErrorHygieneAndAdversarial(ComposeCompileBase):
    def test_missing_layer_errors_have_no_host_paths_or_em_dash(self):
        pack, manifest = build_pack(self.root)
        (pack / "layers" / "03-tools-scripts.md").unlink()
        recompile_and_refresh(pack, "adv-pack", manifest)
        errs, _s = fab.validate_pack(pack)
        joined = "\n".join(errs)
        self.assertTrue(errs)
        self.assertNotIn(chr(8212), joined)
        self.assertNotIn(str(self.root), joined)
        self.assertNotIn(str(ROOT), joined)
        self.assertNotIn("/data/", joined)
        self.assertTrue(all(e.startswith("adv-pack:") for e in errs))

    def test_em_dash_layer_rejected_with_clean_error_text(self):
        bad = "rules with a forbidden dash " + chr(8212) + " inside"
        pack, _m = build_pack(self.root, texts={"01-rules.md": bad})
        errs, _s = fab.validate_pack(pack)
        self.assertTrue(any("em dash" in e for e in errs), errs)
        joined = "\n".join(errs)
        # The literal character must never appear in error messages;
        # the ASCII label "U+2014" is the documented spelling.
        self.assertNotIn(chr(8212), joined)
        self.assert_no_host_leak(joined)
        self.assertTrue(all(e.startswith("adv-pack:") for e in errs))

    def test_non_dict_manifest_raises_clean_type_error(self):
        pack, _m = build_pack(self.root)
        for bad_man in ("nope", 42, None, ["version"]):
            with self.subTest(bad_man=repr(bad_man)):
                with self.assertRaises(TypeError) as ctx:
                    fab.compile_layers_bytes(pack, bad_man)
                message = str(ctx.exception)
                self.assertEqual(message, "manifest must be a dict")
                self.assert_no_host_leak(message)

    def test_validate_missing_incoda_is_clear_and_clean(self):
        pack, _m = build_pack(self.root)
        (pack / "INCODA.md").unlink()
        errs, summary = fab.validate_pack(pack)
        self.assertEqual(summary, {})
        self.assertTrue(any("missing INCODA.md" in e for e in errs), errs)
        self.assert_no_host_leak("\n".join(errs))

    def test_out_of_sync_incoda_detected_after_layer_mutation(self):
        pack, _m = build_pack(self.root)
        (pack / "layers" / "02-skills.md").write_text(
            "mutated skills body never recompiled\n", encoding="utf-8")
        errs, _s = fab.validate_pack(pack)
        self.assertTrue(any("out of sync" in e for e in errs), errs)
        self.assert_no_host_leak("\n".join(errs))

    def test_seeded_random_valid_packs_compile_and_validate_clean(self):
        rng = random.Random(777)
        alphabet = "abcxyz09 "
        for trial in range(8):
            texts = {}
            for name in EXPECTED_LAYERS:
                texts[name] = "".join(
                    rng.choice(alphabet)
                    for _ in range(rng.randint(1, 40))).strip() or "seeded body"
            case = self.root / f"seeded-{trial}"
            case.mkdir()
            pack, _m = build_pack(case, slug=f"seeded-{trial}", texts=texts)
            first, names = fab.compile_layers_bytes(
                pack, {"version": "1.0.0", "tier": "micro"})
            second, _ = fab.compile_layers_bytes(
                pack, {"version": "1.0.0", "tier": "micro"})
            self.assertEqual(first, second)
            self.assertEqual(tuple(names), EXPECTED_LAYERS)
            self.assert_valid(pack)

    def test_truncated_layer_mutation_still_compiles_deterministically(self):
        rng = random.Random(31)
        pack, _m = build_pack(self.root)
        layer = pack / "layers" / "04-exemplars.md"
        body = "exemplar body that will be truncated"
        for cut in range(0, len(body), 7):
            fragment = body[:cut]
            layer.write_text(fragment + "\n" if fragment else "\n",
                             encoding="utf-8")
            first, _n = fab.compile_layers_bytes(
                pack, {"version": "1.0.0", "tier": "micro"})
            second, _n2 = fab.compile_layers_bytes(
                pack, {"version": "1.0.0", "tier": "micro"})
            self.assertEqual(first, second)
            if fragment:
                self.assertIn(fragment.strip(),
                              first.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
