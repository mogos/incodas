"""5-layer pack compilation mutation tests for tools/incodafab.py.

Hermetic stdlib unittest suite. Live coverage uses a deterministic
subset: the first 3 slugs (sorted by pack name) among dynamically
discovered, layered, canonical packs from the real discover_packs.
Mutation coverage copies a live pack into a TemporaryDirectory and
applies exactly one layer mutation, then checks precisely which real
mechanism detects it:

- compile_layers_bytes output change (sorted *.md, NFC, stripped)
- sha256 hash change against the stale manifest hashes
- validate_pack (fix_hashes=False) validation errors

Precise mechanism notes derived from the real code:
- Swapping layer CONTENTS (01 <-> 02) keeps the canonical filename
  list, so no order error fires (compile sorts by filename); detection
  is composed-output drift plus hash mismatch. A faithfully recompiled
  and rehashed swap validates clean.
- Truncating a layer to empty is likewise drift-only: with a stale
  INCODA.md the validator reports out-of-sync and layers_sha mismatch,
  but a faithfully recompiled empty layer validates clean because the
  real validator never requires non-empty layer bodies.
- Deleting a required layer and appending an extra layer file survive
  faithful recompilation: the validator reports missing required
  files / unexpected extra files respectively.
- Duplicating a layer as an extra file is an extra-file mutation;
  duplicating its CONTENT over another layer is drift-only.
- Non-markdown files in layers/ are ignored by the *.md glob: the
  compilation is byte-identical and validation stays clean.

No live pack count is hardcoded. Live packs are only read; all
mutations happen on tempfile copies. Errors are asserted free of
absolute host paths and of U+2014 (chr(8212)).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import os
import re
import shutil
import tempfile
import unicodedata
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"

_spec = importlib.util.spec_from_file_location("incodafab_under_test", TOOL)
assert _spec is not None and _spec.loader is not None
fab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fab)

EM_DASH = chr(8212)
EM_DASH_BYTES = EM_DASH.encode("utf-8")
EXPECTED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)
SUBSET_SIZE = 3
ABS_HOST_RE = re.compile(r"(?<![\w./])/(?:home|Users|root|data|tmp|var|etc)/")
MARKER_RE = re.compile(r"<!-- LAYER: ([^ ]+) -->\n")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalized_body(text: str) -> str:
    return unicodedata.normalize("NFC", text.replace("\r\n", "\n")).strip()


def live_canonical_packs() -> list[pathlib.Path]:
    """Dynamically discovered layered packs with canonical layer sets."""
    out = []
    for pack in fab.discover_packs(ROOT):
        layers = pack / "layers"
        if not layers.is_dir():
            continue
        on_disk = tuple(sorted(p.name for p in layers.glob("*.md") if p.is_file()))
        if on_disk == EXPECTED_LAYERS:
            out.append(pack)
    return sorted(out, key=lambda p: p.name)


LIVE_SUBSET = live_canonical_packs()[:SUBSET_SIZE]


def read_manifest(pack: pathlib.Path) -> dict:
    return json.loads((pack / "manifest.json").read_text(encoding="utf-8"))


def write_manifest(pack: pathlib.Path, manifest: dict) -> None:
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def bodies_by_layer(text: str) -> dict:
    matches = list(MARKER_RE.finditer(text))
    result = {}
    for idx, match in enumerate(matches):
        start = match.end()
        if idx + 1 < len(matches):
            end = matches[idx + 1].start()
        else:
            end = text.index("[INCODA-END]", start)
        result[match.group(1)] = text[start:end].strip()
    return result


def marker_names(text: str) -> list:
    return [m.group(1) for m in MARKER_RE.finditer(text)]


class CleanErrorMixin:
    def assert_clean_errors(self, errs, tmp_root=None) -> None:
        joined = "\n".join(errs)
        self.assertNotIn(EM_DASH, joined)
        self.assertNotIn(str(ROOT) + "/", joined)
        if tmp_root is not None:
            self.assertNotIn(str(tmp_root) + "/", joined)
            self.assertNotIn(str(pathlib.Path(tmp_root).resolve()) + "/", joined)
        home = os.environ.get("HOME") or ""
        if home and home != "/":
            self.assertNotIn(home + "/", joined)
        self.assertNotIn("/home/", joined)
        self.assertNotIn("/root/", joined)
        self.assertIsNone(ABS_HOST_RE.search(joined), joined)


class TestLiveSubsetCompilation(CleanErrorMixin, unittest.TestCase):
    """Read-only checks on the first N sorted live packs."""

    def test_subset_is_first_sorted_slugs_of_dynamic_discovery(self) -> None:
        all_canonical = live_canonical_packs()
        self.assertGreaterEqual(len(all_canonical), SUBSET_SIZE)
        self.assertEqual(len(LIVE_SUBSET), SUBSET_SIZE)
        self.assertEqual(
            [p.name for p in LIVE_SUBSET],
            [p.name for p in all_canonical[:SUBSET_SIZE]],
        )
        names = [p.name for p in LIVE_SUBSET]
        self.assertEqual(names, sorted(names))
        self.assertEqual(len(set(names)), SUBSET_SIZE)
        self.assertEqual(tuple(fab.REQUIRED_5_LAYERS), EXPECTED_LAYERS)

    def test_live_incoda_equals_real_compile_output(self) -> None:
        self.assertTrue(LIVE_SUBSET)
        for pack in LIVE_SUBSET:
            with self.subTest(pack=pack.name):
                manifest = read_manifest(pack)
                compiled, names = fab.compile_layers_bytes(pack, manifest)
                self.assertEqual(tuple(names), EXPECTED_LAYERS)
                self.assertEqual((pack / "INCODA.md").read_bytes(), compiled)

    def test_live_layer_markers_in_canonical_order_with_bodies(self) -> None:
        self.assertTrue(LIVE_SUBSET)
        for pack in LIVE_SUBSET:
            with self.subTest(pack=pack.name):
                text = (pack / "INCODA.md").read_text(encoding="utf-8")
                self.assertEqual(marker_names(text), list(EXPECTED_LAYERS))
                for name in EXPECTED_LAYERS:
                    self.assertEqual(text.count(f"<!-- LAYER: {name} -->"), 1, name)
                found = bodies_by_layer(text)
                for name in EXPECTED_LAYERS:
                    expected = normalized_body(
                        (pack / "layers" / name).read_text(encoding="utf-8")
                    )
                    self.assertTrue(expected, name)
                    self.assertEqual(found[name], expected, name)
                lines = text.splitlines()
                self.assertTrue(lines[0].startswith(f"[INCODA-PREFIX: {pack.name}"))
                self.assertEqual(lines[-1], "[INCODA-END]")

    def test_live_manifest_hashes_match_independent_sha256(self) -> None:
        self.assertTrue(LIVE_SUBSET)
        for pack in LIVE_SUBSET:
            with self.subTest(pack=pack.name):
                raw = (pack / "INCODA.md").read_bytes()
                manifest = read_manifest(pack)
                self.assertEqual(manifest.get("slug"), pack.name)
                self.assertEqual(manifest.get("byte0_sha256"), sha256_hex(raw))
                self.assertEqual(manifest.get("layers_sha256"), sha256_hex(raw))
                self.assertEqual(
                    manifest.get("actual_tokens_est"),
                    fab.est_tokens(raw.decode("utf-8")),
                )

    def test_live_subset_has_no_emdash_or_host_paths(self) -> None:
        self.assertTrue(LIVE_SUBSET)
        for pack in LIVE_SUBSET:
            with self.subTest(pack=pack.name):
                surfaces = [pack / "INCODA.md", pack / "manifest.json"]
                surfaces += sorted((pack / "layers").glob("*.md"))
                for path in surfaces:
                    data = path.read_bytes()
                    self.assertNotIn(EM_DASH_BYTES, data, path.name)
                    self.assertNotIn((str(ROOT) + "/").encode("utf-8"), data, path.name)

    def test_live_packs_validate_clean_and_stay_unmodified(self) -> None:
        self.assertTrue(LIVE_SUBSET)
        for pack in LIVE_SUBSET:
            with self.subTest(pack=pack.name):
                incoda_before = (pack / "INCODA.md").read_bytes()
                manifest_before = (pack / "manifest.json").read_bytes()
                errs, summary = fab.validate_pack(pack, fix_hashes=False)
                self.assertEqual(errs, [], f"{pack.name}: {errs}")
                self.assert_clean_errors(errs)
                self.assertEqual(summary.get("slug"), pack.name)
                self.assertTrue(summary.get("has_layers"))
                self.assertEqual((pack / "INCODA.md").read_bytes(), incoda_before)
                self.assertEqual(
                    (pack / "manifest.json").read_bytes(), manifest_before
                )


class MutationBase(CleanErrorMixin, unittest.TestCase):
    """Helpers for mutations on tempfile copies of the first live pack."""

    def setUp(self) -> None:
        self.assertTrue(LIVE_SUBSET, "no canonical layered live packs discovered")
        self._tmp = tempfile.TemporaryDirectory(prefix="pack_layer_mutation_")
        self.addCleanup(self._tmp.cleanup)
        self.tmp_root = pathlib.Path(self._tmp.name)
        self._counter = 0

    def fresh_copy(self):
        # The copy directory must keep the exact slug name: the real
        # compiler embeds pack_dir.name in the header and validate_pack
        # requires manifest slug == directory name.
        src = LIVE_SUBSET[0]
        dst = self.tmp_root / src.name
        shutil.copytree(src, dst)
        return dst

    def recompile_and_rehash(self, pack: pathlib.Path) -> bytes:
        """Faithfully rebuild INCODA.md and manifest hashes from layers."""
        manifest = read_manifest(pack)
        compiled, _names = fab.compile_layers_bytes(pack, manifest)
        (pack / "INCODA.md").write_bytes(compiled)
        digest = sha256_hex(compiled)
        manifest["byte0_sha256"] = digest
        manifest["layers_sha256"] = digest
        manifest["actual_tokens_est"] = fab.est_tokens(compiled.decode("utf-8"))
        write_manifest(pack, manifest)
        return compiled

    def validate(self, pack: pathlib.Path):
        return fab.validate_pack(pack, fix_hashes=False)


class TestSwapLayers01And02(MutationBase):
    def _swap_contents(self, pack: pathlib.Path):
        layers = pack / "layers"
        body01 = (layers / "01-rules.md").read_bytes()
        body02 = (layers / "02-skills.md").read_bytes()
        (layers / "01-rules.md").write_bytes(body02)
        (layers / "02-skills.md").write_bytes(body01)
        return body01, body02

    def test_swap_changes_compiled_output_and_hash(self) -> None:
        pack = self.fresh_copy()
        manifest = read_manifest(pack)
        original = (pack / "INCODA.md").read_bytes()
        body01, body02 = self._swap_contents(pack)
        self.assertNotEqual(
            normalized_body(body01.decode("utf-8")),
            normalized_body(body02.decode("utf-8")),
        )
        compiled, names = fab.compile_layers_bytes(pack, manifest)
        self.assertEqual(tuple(names), EXPECTED_LAYERS)
        self.assertNotEqual(compiled, original)
        self.assertNotEqual(sha256_hex(compiled), manifest["layers_sha256"])
        self.assertNotEqual(sha256_hex(compiled), manifest["byte0_sha256"])
        found = bodies_by_layer(compiled.decode("utf-8"))
        self.assertEqual(
            found["01-rules.md"], normalized_body(body02.decode("utf-8"))
        )
        self.assertEqual(
            found["02-skills.md"], normalized_body(body01.decode("utf-8"))
        )

    def test_swap_stale_incoda_rejected_by_drift_and_hash(self) -> None:
        pack = self.fresh_copy()
        self._swap_contents(pack)
        errs, _summary = self.validate(pack)
        self.assertTrue(errs)
        self.assertTrue(any("out of sync with layers" in e for e in errs), errs)
        self.assertTrue(any("layers_sha256 mismatch" in e for e in errs), errs)
        self.assertFalse(any("missing required 5-layer" in e for e in errs), errs)
        self.assertFalse(any("unexpected extra" in e for e in errs), errs)
        self.assertFalse(any("order must be exactly" in e for e in errs), errs)
        self.assert_clean_errors(errs, self.tmp_root)

    def test_swap_recompiled_validates_clean_but_differs_from_original(self) -> None:
        pack = self.fresh_copy()
        original = (pack / "INCODA.md").read_bytes()
        self._swap_contents(pack)
        compiled = self.recompile_and_rehash(pack)
        self.assertNotEqual(compiled, original)
        self.assertEqual(marker_names(compiled.decode("utf-8")), list(EXPECTED_LAYERS))
        errs, _summary = self.validate(pack)
        self.assertEqual(errs, [])


class TestDuplicateLayer(MutationBase):
    DUP_NAME = "01-rules-duplicate.md"

    def test_duplicate_file_changes_compiled_output_and_names(self) -> None:
        pack = self.fresh_copy()
        manifest = read_manifest(pack)
        original = (pack / "INCODA.md").read_bytes()
        shutil.copyfile(
            pack / "layers" / "01-rules.md", pack / "layers" / self.DUP_NAME
        )
        compiled, names = fab.compile_layers_bytes(pack, manifest)
        self.assertEqual(
            tuple(names),
            (
                "00-persona.md",
                "01-rules-duplicate.md",
                "01-rules.md",
                "02-skills.md",
                "03-tools-scripts.md",
                "04-exemplars.md",
            ),
        )
        self.assertNotEqual(compiled, original)
        self.assertNotEqual(sha256_hex(compiled), manifest["layers_sha256"])
        self.assertEqual(compiled.decode("utf-8").count("<!-- LAYER: 01-rules-duplicate.md -->"), 1)

    def test_duplicate_file_stale_incoda_rejected_as_extra(self) -> None:
        pack = self.fresh_copy()
        shutil.copyfile(
            pack / "layers" / "01-rules.md", pack / "layers" / self.DUP_NAME
        )
        errs, _summary = self.validate(pack)
        self.assertTrue(any("unexpected extra" in e for e in errs), errs)
        self.assertTrue(any(self.DUP_NAME in e for e in errs), errs)
        self.assertTrue(any("out of sync with layers" in e for e in errs), errs)
        self.assertTrue(any("layers_sha256 mismatch" in e for e in errs), errs)
        self.assertFalse(any("missing required 5-layer" in e for e in errs), errs)
        self.assert_clean_errors(errs, self.tmp_root)

    def test_duplicate_file_recompiled_still_rejected_as_extra(self) -> None:
        pack = self.fresh_copy()
        shutil.copyfile(
            pack / "layers" / "01-rules.md", pack / "layers" / self.DUP_NAME
        )
        self.recompile_and_rehash(pack)
        errs, _summary = self.validate(pack)
        self.assertTrue(any("unexpected extra" in e for e in errs), errs)
        self.assertTrue(any(self.DUP_NAME in e for e in errs), errs)
        self.assertFalse(any("missing required 5-layer" in e for e in errs), errs)
        self.assert_clean_errors(errs, self.tmp_root)

    def test_duplicate_content_over_other_layer_is_drift_only(self) -> None:
        pack = self.fresh_copy()
        manifest = read_manifest(pack)
        original = (pack / "INCODA.md").read_bytes()
        body01 = (pack / "layers" / "01-rules.md").read_bytes()
        (pack / "layers" / "02-skills.md").write_bytes(body01)
        compiled, names = fab.compile_layers_bytes(pack, manifest)
        self.assertEqual(tuple(names), EXPECTED_LAYERS)
        self.assertNotEqual(compiled, original)
        self.assertNotEqual(sha256_hex(compiled), manifest["layers_sha256"])
        expected01 = normalized_body(body01.decode("utf-8"))
        self.assertEqual(compiled.decode("utf-8").count(expected01), 2)
        errs_stale, _s = self.validate(pack)
        self.assertTrue(
            any("out of sync with layers" in e for e in errs_stale), errs_stale
        )
        self.recompile_and_rehash(pack)
        errs, _summary = self.validate(pack)
        self.assertEqual(errs, [])


class TestTruncateLayerToEmpty(MutationBase):
    def test_empty_layer_changes_compiled_output_and_hash(self) -> None:
        pack = self.fresh_copy()
        manifest = read_manifest(pack)
        original = (pack / "INCODA.md").read_bytes()
        old_body = normalized_body(
            (pack / "layers" / "02-skills.md").read_text(encoding="utf-8")
        )
        self.assertTrue(old_body)
        (pack / "layers" / "02-skills.md").write_text("\n", encoding="utf-8")
        compiled, names = fab.compile_layers_bytes(pack, manifest)
        self.assertEqual(tuple(names), EXPECTED_LAYERS)
        self.assertNotEqual(compiled, original)
        self.assertNotEqual(sha256_hex(compiled), manifest["layers_sha256"])
        text = compiled.decode("utf-8")
        self.assertNotIn(old_body, text)
        self.assertEqual(bodies_by_layer(text)["02-skills.md"], "")

    def test_empty_layer_stale_incoda_rejected_by_drift_only(self) -> None:
        pack = self.fresh_copy()
        (pack / "layers" / "02-skills.md").write_text("\n", encoding="utf-8")
        errs, _summary = self.validate(pack)
        self.assertTrue(any("out of sync with layers" in e for e in errs), errs)
        self.assertTrue(any("layers_sha256 mismatch" in e for e in errs), errs)
        self.assertFalse(any("missing required 5-layer" in e for e in errs), errs)
        self.assertFalse(any("unexpected extra" in e for e in errs), errs)
        self.assertFalse(any("order must be exactly" in e for e in errs), errs)
        self.assert_clean_errors(errs, self.tmp_root)

    def test_empty_layer_recompiled_validates_clean_but_differs(self) -> None:
        pack = self.fresh_copy()
        original = (pack / "INCODA.md").read_bytes()
        (pack / "layers" / "02-skills.md").write_text("\n", encoding="utf-8")
        compiled = self.recompile_and_rehash(pack)
        self.assertNotEqual(compiled, original)
        self.assertNotEqual(sha256_hex(compiled), sha256_hex(original))
        errs, _summary = self.validate(pack)
        self.assertEqual(errs, [])


class TestDeleteLayer(MutationBase):
    def test_delete_changes_compiled_output_and_names(self) -> None:
        pack = self.fresh_copy()
        manifest = read_manifest(pack)
        original = (pack / "INCODA.md").read_bytes()
        (pack / "layers" / "02-skills.md").unlink()
        compiled, names = fab.compile_layers_bytes(pack, manifest)
        self.assertEqual(
            tuple(names),
            (
                "00-persona.md",
                "01-rules.md",
                "03-tools-scripts.md",
                "04-exemplars.md",
            ),
        )
        self.assertNotEqual(compiled, original)
        self.assertNotEqual(sha256_hex(compiled), manifest["layers_sha256"])
        self.assertNotIn("<!-- LAYER: 02-skills.md -->", compiled.decode("utf-8"))

    def test_delete_stale_incoda_rejected_as_missing(self) -> None:
        pack = self.fresh_copy()
        (pack / "layers" / "02-skills.md").unlink()
        errs, _summary = self.validate(pack)
        self.assertTrue(any("missing required 5-layer" in e for e in errs), errs)
        self.assertTrue(any("02-skills.md" in e for e in errs), errs)
        self.assertTrue(any("out of sync with layers" in e for e in errs), errs)
        self.assertFalse(any("unexpected extra" in e for e in errs), errs)
        self.assert_clean_errors(errs, self.tmp_root)

    def test_delete_recompiled_still_rejected_as_missing(self) -> None:
        pack = self.fresh_copy()
        (pack / "layers" / "02-skills.md").unlink()
        compiled = self.recompile_and_rehash(pack)
        self.assertEqual(
            marker_names(compiled.decode("utf-8")),
            ["00-persona.md", "01-rules.md", "03-tools-scripts.md", "04-exemplars.md"],
        )
        errs, _summary = self.validate(pack)
        self.assertTrue(any("missing required 5-layer" in e for e in errs), errs)
        self.assertTrue(any("02-skills.md" in e for e in errs), errs)
        self.assertFalse(any("unexpected extra" in e for e in errs), errs)
        self.assert_clean_errors(errs, self.tmp_root)


class TestAppendExtraLayerFile(MutationBase):
    EXTRA_NAME = "05-extra.md"
    EXTRA_TEXT = "Extra orphan layer appended by the mutation harness.\n"

    def test_extra_file_changes_compiled_output_and_names(self) -> None:
        pack = self.fresh_copy()
        manifest = read_manifest(pack)
        original = (pack / "INCODA.md").read_bytes()
        (pack / "layers" / self.EXTRA_NAME).write_text(
            self.EXTRA_TEXT, encoding="utf-8"
        )
        compiled, names = fab.compile_layers_bytes(pack, manifest)
        self.assertEqual(tuple(names), EXPECTED_LAYERS + (self.EXTRA_NAME,))
        self.assertNotEqual(compiled, original)
        self.assertNotEqual(sha256_hex(compiled), manifest["layers_sha256"])
        found = bodies_by_layer(compiled.decode("utf-8"))
        self.assertEqual(found[self.EXTRA_NAME], normalized_body(self.EXTRA_TEXT))

    def test_extra_file_stale_incoda_rejected_as_extra(self) -> None:
        pack = self.fresh_copy()
        (pack / "layers" / self.EXTRA_NAME).write_text(
            self.EXTRA_TEXT, encoding="utf-8"
        )
        errs, _summary = self.validate(pack)
        self.assertTrue(any("unexpected extra" in e for e in errs), errs)
        self.assertTrue(any(self.EXTRA_NAME in e for e in errs), errs)
        self.assertTrue(any("out of sync with layers" in e for e in errs), errs)
        self.assertTrue(any("layers_sha256 mismatch" in e for e in errs), errs)
        self.assertFalse(any("missing required 5-layer" in e for e in errs), errs)
        self.assert_clean_errors(errs, self.tmp_root)

    def test_extra_file_recompiled_still_rejected_as_extra(self) -> None:
        pack = self.fresh_copy()
        (pack / "layers" / self.EXTRA_NAME).write_text(
            self.EXTRA_TEXT, encoding="utf-8"
        )
        self.recompile_and_rehash(pack)
        errs, _summary = self.validate(pack)
        self.assertTrue(any("unexpected extra" in e for e in errs), errs)
        self.assertTrue(any(self.EXTRA_NAME in e for e in errs), errs)
        self.assertFalse(any("missing required 5-layer" in e for e in errs), errs)
        self.assert_clean_errors(errs, self.tmp_root)


class TestIgnoredNonMarkdownExtra(MutationBase):
    def test_extra_text_file_is_ignored_by_md_glob(self) -> None:
        pack = self.fresh_copy()
        manifest = read_manifest(pack)
        original = (pack / "INCODA.md").read_bytes()
        (pack / "layers" / "05-extra.txt").write_text(
            "Non-markdown extra file that the glob must ignore.\n", encoding="utf-8"
        )
        compiled, names = fab.compile_layers_bytes(pack, manifest)
        self.assertEqual(tuple(names), EXPECTED_LAYERS)
        self.assertEqual(compiled, original)
        self.assertEqual(sha256_hex(compiled), manifest["layers_sha256"])
        errs, _summary = self.validate(pack)
        self.assertEqual(errs, [])
        self.assert_clean_errors(errs, self.tmp_root)


class TestMutationsAcrossSubset(MutationBase):
    """Each required mutation is detected on every pack in the subset."""

    def test_swap_delete_and_extra_detected_for_each_subset_pack(self) -> None:
        self.assertEqual(len(LIVE_SUBSET), SUBSET_SIZE)
        for src in LIVE_SUBSET:
            for mutation in ("swap-contents", "delete-02", "append-extra"):
                with self.subTest(pack=src.name, mutation=mutation):
                    # Keep the exact slug name; see fresh_copy.
                    case_root = self.tmp_root / f"{mutation}-{src.name}"
                    case_root.mkdir()
                    pack = case_root / src.name
                    shutil.copytree(src, pack)
                    layers = pack / "layers"
                    if mutation == "swap-contents":
                        body01 = (layers / "01-rules.md").read_bytes()
                        body02 = (layers / "02-skills.md").read_bytes()
                        self.assertNotEqual(body01, body02, src.name)
                        (layers / "01-rules.md").write_bytes(body02)
                        (layers / "02-skills.md").write_bytes(body01)
                        errs, _s = self.validate(pack)
                        self.assertTrue(
                            any("out of sync with layers" in e for e in errs), errs
                        )
                    elif mutation == "delete-02":
                        (layers / "02-skills.md").unlink()
                        errs, _s = self.validate(pack)
                        self.assertTrue(
                            any("missing required 5-layer" in e for e in errs), errs
                        )
                    else:
                        (layers / "05-extra.md").write_text(
                            "Orphan extra layer for subset mutation.\n",
                            encoding="utf-8",
                        )
                        errs, _s = self.validate(pack)
                        self.assertTrue(
                            any("unexpected extra" in e for e in errs), errs
                        )
                    self.assert_clean_errors(errs, self.tmp_root)


if __name__ == "__main__":
    unittest.main()
