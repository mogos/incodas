#!/usr/bin/env python3
"""Pack roundtrip determinism tests for tools/incodafab.py.

How the tool locates the repo root (read from tools/incodafab.py):
  DEFAULT_ROOT = str(pathlib.Path(__file__).resolve().parent.parent)
  The "pack" subcommand takes --slug (required) and --root (default
  DEFAULT_ROOT), so a copy of the tool at <root>/tools/incodafab.py packs
  <root>/<slug> when invoked without --root, regardless of the cwd.

Format (read from compile_layers_bytes in tools/incodafab.py):
  line 1:  [INCODA-PREFIX: <slug> | v<version> | tier=<tier> | IMMUTABLE |
           PINNED_BYTE_0 | NEVER_COMPACT]
  then, for each layers/*.md file in sorted order:
           <!-- LAYER: <name> --> followed by the NFC-normalized,
           CRLF-normalized, stripped layer text
  final line: [INCODA-END], exactly one trailing LF.

These tests never mutate the real packs: each test builds a tempfile
mirror containing a copy of tools/incodafab.py and a copy of one
known-valid pack, then runs the real CLI there twice. Nothing is skipped:
if the mirror or the tool invocation is impossible, the test fails with
the probed tool error (exit code plus stdout/stderr).
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest

SLUG = "elite-swe-systems-architect"

REQUIRED_LAYER_NAMES = [
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
]

EM_DASH = chr(0x2014)

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE_TOOL = REPO_ROOT / "tools" / "incodafab.py"
SOURCE_PACK = REPO_ROOT / SLUG


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def expected_compile(pack_dir: pathlib.Path, manifest: dict) -> bytes:
    """Independent oracle reimplementing compile_layers_bytes from source."""
    layers_dir = pack_dir / "layers"
    layer_files = sorted(p for p in layers_dir.glob("*.md") if p.is_file())
    slug = pack_dir.name
    ver = str(manifest.get("version") or "2.0.0")
    tier = str(manifest.get("tier") or "full")
    parts = [
        f"[INCODA-PREFIX: {slug} | v{ver} | tier={tier} | "
        "IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
    ]
    for lf in layer_files:
        txt = unicodedata.normalize(
            "NFC", lf.read_text(encoding="utf-8").replace("\r\n", "\n")
        ).strip()
        parts.append(f"\n<!-- LAYER: {lf.name} -->\n{txt}")
    parts.append("\n[INCODA-END]")
    return ("\n".join(parts).rstrip("\n") + "\n").encode("utf-8")


class PackRoundtripDeterminismTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="incoda_pack_roundtrip_")
        self.addCleanup(self._tmp.cleanup)
        self.mirror_root = pathlib.Path(self._tmp.name) / "mirror"
        self._build_mirror(self.mirror_root)
        self.mirror_pack = self.mirror_root / SLUG
        self.mirror_tool = self.mirror_root / "tools" / "incodafab.py"
        # Fingerprint the real pack so tests can prove it was never mutated.
        self.source_incoda_sha = sha256_bytes(
            (SOURCE_PACK / "INCODA.md").read_bytes()
        )
        self.source_manifest_sha = sha256_bytes(
            (SOURCE_PACK / "manifest.json").read_bytes()
        )

    def _build_mirror(self, mirror_root: pathlib.Path) -> None:
        if not SOURCE_TOOL.is_file():
            self.fail(f"mirror source missing, cannot build mirror: {SOURCE_TOOL}")
        if not (SOURCE_PACK / "layers").is_dir():
            self.fail(f"mirror source pack has no layers/ dir: {SOURCE_PACK}")
        if not (SOURCE_PACK / "manifest.json").is_file():
            self.fail(
                f"mirror source pack has no manifest.json: {SOURCE_PACK}"
            )
        (mirror_root / "tools").mkdir(parents=True)
        shutil.copy2(SOURCE_TOOL, mirror_root / "tools" / "incodafab.py")
        shutil.copytree(SOURCE_PACK, mirror_root / SLUG)

    def _run_pack(self, tool: pathlib.Path, slug: str = SLUG) -> subprocess.CompletedProcess:
        # No --root on purpose: the tool must derive the root from its own
        # file location (<mirror>/tools/incodafab.py -> <mirror>). Running
        # with cwd inside <mirror>/tools makes a cwd-based root lookup fail,
        # so this discriminates __file__-based location from cwd-based.
        return subprocess.run(
            [sys.executable, str(tool), "pack", "--slug", slug],
            cwd=str(tool.parent),
            capture_output=True,
            text=True,
            timeout=60,
        )

    def _run_pack_ok(self, tool: pathlib.Path, slug: str = SLUG) -> subprocess.CompletedProcess:
        proc = self._run_pack(tool, slug)
        if proc.returncode != 0:
            self.fail(
                "pack invocation on mirrored pack failed (not skipped): "
                f"exit={proc.returncode} stdout={proc.stdout!r} "
                f"stderr={proc.stderr!r} tool={tool} slug={slug!r}"
            )
        return proc

    def _read_packed_state(self, pack_dir: pathlib.Path) -> tuple[bytes, bytes, dict]:
        incoda_bytes = (pack_dir / "INCODA.md").read_bytes()
        manifest_bytes = (pack_dir / "manifest.json").read_bytes()
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        return incoda_bytes, manifest_bytes, manifest

    def _assert_source_pack_untouched(self) -> None:
        self.assertEqual(
            sha256_bytes((SOURCE_PACK / "INCODA.md").read_bytes()),
            self.source_incoda_sha,
            "real pack INCODA.md mutated by mirrored pack runs",
        )
        self.assertEqual(
            sha256_bytes((SOURCE_PACK / "manifest.json").read_bytes()),
            self.source_manifest_sha,
            "real pack manifest.json mutated by mirrored pack runs",
        )

    def test_pack_twice_is_byte_deterministic(self) -> None:
        # Tamper only the mirror: stale INCODA.md and stale manifest hash.
        # A real recompile from layers/ must repair both, deterministically.
        (self.mirror_pack / "INCODA.md").write_bytes(b"STALE PLACEHOLDER\n")
        man_path = self.mirror_pack / "manifest.json"
        tampered = json.loads(man_path.read_text(encoding="utf-8"))
        tampered["byte0_sha256"] = "0" * 64
        man_path.write_text(json.dumps(tampered, indent=2) + "\n", encoding="utf-8")

        proc1 = self._run_pack_ok(self.mirror_tool)
        self.assertIn(f"PACKED {SLUG} (5 layers", proc1.stdout)
        bytes1, man_bytes1, man1 = self._read_packed_state(self.mirror_pack)

        proc2 = self._run_pack_ok(self.mirror_tool)
        self.assertIn(f"PACKED {SLUG} (5 layers", proc2.stdout)
        bytes2, man_bytes2, man2 = self._read_packed_state(self.mirror_pack)

        # Core determinism contract across the two runs.
        self.assertEqual(bytes1, bytes2, "INCODA.md bytes differ across pack runs")
        self.assertEqual(man_bytes1, man_bytes2, "manifest bytes differ across pack runs")
        self.assertEqual(man1, man2, "parsed manifest differs across pack runs")
        sha1 = sha256_bytes(bytes1)
        sha2 = sha256_bytes(bytes2)
        self.assertEqual(sha1, sha2)
        self.assertEqual(man1.get("byte0_sha256"), sha1)
        self.assertEqual(man2.get("byte0_sha256"), sha2)
        self.assertEqual(man1.get("byte0_sha256"), man2.get("byte0_sha256"))

        # Format contract: first line is the INCODA prefix, final line is
        # [INCODA-END], exactly one trailing LF, LF-only, no BOM, no em dash.
        self.assertFalse(bytes1.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM present")
        self.assertNotIn(b"\r", bytes1, "CR byte present (LF only required)")
        self.assertTrue(bytes1.endswith(b"\n"), "missing trailing LF")
        self.assertFalse(bytes1.endswith(b"\n\n"), "more than one trailing LF")
        text = bytes1.decode("utf-8")
        self.assertNotIn(EM_DASH, text, "U+2014 em dash present in packed output")
        lines = text.splitlines()
        self.assertTrue(lines, "packed output is empty")
        version = str(man1.get("version") or "2.0.0")
        tier = str(man1.get("tier") or "full")
        expected_first = (
            f"[INCODA-PREFIX: {SLUG} | v{version} | tier={tier} | "
            "IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
        )
        self.assertEqual(lines[0], expected_first)
        self.assertTrue(lines[0].startswith("[INCODA-PREFIX: "))
        self.assertEqual(lines[-1], "[INCODA-END]")
        self.assertEqual(lines[-1].strip(), "[INCODA-END]")

        # Layer concatenation order 00 to 04, per compile_layers_bytes:
        # sorted layers/*.md, each preceded by its LAYER marker, content in
        # sequence after its marker.
        layers_dir = self.mirror_pack / "layers"
        on_disk = sorted(p.name for p in layers_dir.glob("*.md") if p.is_file())
        self.assertEqual(on_disk, REQUIRED_LAYER_NAMES)
        positions = []
        for name in REQUIRED_LAYER_NAMES:
            marker = f"<!-- LAYER: {name} -->"
            idx = text.find(marker)
            self.assertNotEqual(idx, -1, f"missing layer marker {marker!r}")
            self.assertEqual(text.count(marker), 1, f"duplicate layer marker {marker!r}")
            layer_text = unicodedata.normalize(
                "NFC",
                (layers_dir / name)
                .read_text(encoding="utf-8")
                .replace("\r\n", "\n"),
            ).strip()
            self.assertTrue(layer_text, f"layer {name} is empty after strip")
            content_idx = text.find(layer_text, idx)
            self.assertNotEqual(
                content_idx, -1, f"layer {name} content not found after its marker"
            )
            positions.append((idx, content_idx))
        for (prev_marker, _), (next_marker, _) in zip(positions, positions[1:]):
            self.assertLess(prev_marker, next_marker, "layer markers out of order")
        for (marker_idx, content_idx), (next_marker_idx, _) in zip(
            positions, positions[1:]
        ):
            self.assertLess(
                content_idx, next_marker_idx, "layer content bleeding into next layer"
            )

        # Differential oracle: packed bytes equal an independent recompile.
        self.assertEqual(bytes1, expected_compile(self.mirror_pack, man1))

        # Real pack untouched by all mirrored runs.
        self._assert_source_pack_untouched()

    def test_independent_mirror_gives_identical_bytes(self) -> None:
        # A second, freshly built mirror at a different path must produce
        # byte-identical output (no temp-path leakage into packed bytes).
        self._run_pack_ok(self.mirror_tool)
        bytes1, _, man1 = self._read_packed_state(self.mirror_pack)

        other_root = pathlib.Path(self._tmp.name) / "mirror2"
        self._build_mirror(other_root)
        other_tool = other_root / "tools" / "incodafab.py"
        self._run_pack_ok(other_tool)
        bytes2, _, man2 = self._read_packed_state(other_root / SLUG)

        self.assertEqual(bytes1, bytes2, "packed bytes differ across mirror paths")
        self.assertEqual(man1.get("byte0_sha256"), man2.get("byte0_sha256"))
        self.assertEqual(man1.get("byte0_sha256"), sha256_bytes(bytes2))
        self._assert_source_pack_untouched()

    def test_pack_unknown_slug_fails_loudly_with_tool_error(self) -> None:
        # Mirror invocation impossible for a nonexistent slug must fail with
        # the probed tool error surfaced, never be skipped or swallowed.
        bogus = "definitely-not-a-real-pack-slug"
        proc = self._run_pack(self.mirror_tool, slug=bogus)
        self.assertNotEqual(proc.returncode, 0, "pack of unknown slug unexpectedly succeeded")
        combined = proc.stdout + proc.stderr
        self.assertIn("FAIL: missing", combined)
        self.assertIn(bogus, combined)
        self.assertIn("layers", combined)
        self._assert_source_pack_untouched()


if __name__ == "__main__":
    unittest.main()
