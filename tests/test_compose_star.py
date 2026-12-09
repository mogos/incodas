"""Self-contained unittest suite for ``incodafab.py compose-star``.

The suite runs the real CLI against the known-valid
``elite-swe-systems-architect`` pack, writing outputs only under
tempfile directories that are cleaned up afterwards.

Key contract (from ``cmd_compose_star`` in tools/incodafab.py)::

    composed = slot0.rstrip(b"\\n") + b"\\n\\n" + slot1.lstrip(b"\\n")
    if not composed.endswith(b"\\n"):
        composed += b"\\n"

where ``slot0`` is the bytes of ``_star/STAR-INCODA-PREFIX.md`` and
``slot1`` is the bytes of ``<slug>/INCODA.md``.
"""

import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"
SLOT0_PATH = ROOT / "_star" / "STAR-INCODA-PREFIX.md"
SLUG = "elite-swe-systems-architect"
PACK_PATH = ROOT / SLUG / "INCODA.md"
PACK_HEADER = b"[INCODA-PREFIX: elite-swe-systems-architect"
RUN_TIMEOUT = 60


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def expected_composed(slot0_bytes, pack_bytes):
    """Replicate the exact join defined by cmd_compose_star."""
    composed = slot0_bytes.rstrip(b"\n") + b"\n\n" + pack_bytes.lstrip(b"\n")
    if not composed.endswith(b"\n"):
        composed += b"\n"
    return composed


def run_compose_star(extra_args, out_path=None):
    cmd = [sys.executable, str(TOOL), "compose-star", "--slug", SLUG]
    if out_path is not None:
        cmd += ["--out", str(out_path)]
    cmd += list(extra_args)
    cmd += ["--root", str(ROOT)]
    return subprocess.run(
        cmd, capture_output=True, timeout=RUN_TIMEOUT, check=False
    )


class TestComposeStar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.slot0_bytes = SLOT0_PATH.read_bytes()
        cls.pack_bytes = PACK_PATH.read_bytes()
        cls.expected = expected_composed(cls.slot0_bytes, cls.pack_bytes)

    def setUp(self):
        self.assertTrue(TOOL.is_file(), f"tool missing: {TOOL}")
        self.assertTrue(SLOT0_PATH.is_file(), f"Slot 0 missing: {SLOT0_PATH}")
        self.assertTrue(PACK_PATH.is_file(), f"pack missing: {PACK_PATH}")
        self.assertGreater(len(self.slot0_bytes), 0)
        self.assertGreater(len(self.pack_bytes), 0)

    def compose_to_file(self, tmpdir, name="composed.md"):
        out_path = pathlib.Path(tmpdir) / name
        proc = run_compose_star([], out_path=out_path)
        return proc, out_path

    def test_compose_star_exits_zero_and_writes_output(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            proc, out_path = self.compose_to_file(tmpdir)
            self.assertEqual(
                proc.returncode, 0, f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
            )
            self.assertTrue(out_path.is_file())
            self.assertGreater(out_path.stat().st_size, 0)
            self.assertEqual(out_path.read_bytes(), self.expected)

    def test_compose_star_is_byte_identical_across_two_runs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            proc1, out1 = self.compose_to_file(tmpdir, "first.md")
            proc2, out2 = self.compose_to_file(tmpdir, "second.md")
            self.assertEqual(proc1.returncode, 0, proc1.stderr)
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            bytes1 = out1.read_bytes()
            bytes2 = out2.read_bytes()
            self.assertEqual(bytes1, bytes2)
            self.assertEqual(sha256_hex(bytes1), sha256_hex(bytes2))
            self.assertEqual(sha256_hex(bytes1), sha256_hex(self.expected))

    def test_output_begins_with_exact_slot0_bytes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            proc, out_path = self.compose_to_file(tmpdir)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            composed = out_path.read_bytes()
            self.assertTrue(
                composed.startswith(self.slot0_bytes),
                "composed output must begin with the exact Slot 0 bytes",
            )
            self.assertTrue(composed.startswith(self.slot0_bytes.rstrip(b"\n")))

    def test_pack_content_follows_slot0_with_exact_tool_join(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            proc, out_path = self.compose_to_file(tmpdir)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            composed = out_path.read_bytes()
            # Exact join as defined in cmd_compose_star.
            self.assertEqual(composed, self.expected)
            join_at = len(self.slot0_bytes.rstrip(b"\n")) + 2
            self.assertEqual(composed[join_at:], self.pack_bytes.lstrip(b"\n"))
            self.assertEqual(composed[join_at:], self.pack_bytes)
            # The separator between stripped Slot 0 and pack is one blank line.
            prefix = self.slot0_bytes.rstrip(b"\n")
            self.assertEqual(composed[len(prefix):join_at], b"\n\n")

    def test_exactly_one_pack_header_and_ends_with_incoda_end(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            proc, out_path = self.compose_to_file(tmpdir)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            composed = out_path.read_bytes()
            # Exactly one header belonging to this pack. Slot 0 mentions the
            # token inline inside backticks, so a naive raw count of the
            # token would count that prose mention as well; the pack header
            # is identified by its slug and by occupying a line of its own.
            self.assertEqual(composed.count(PACK_HEADER), 1)
            text = composed.decode("utf-8")
            header_lines = [
                line for line in text.splitlines()
                if line.startswith("[INCODA-PREFIX:")
            ]
            self.assertEqual(len(header_lines), 1)
            self.assertTrue(header_lines[0].startswith(PACK_HEADER.decode("utf-8")))
            # Composed output ends with the pack terminator line.
            self.assertTrue(composed.endswith(b"[INCODA-END]\n"))
            self.assertEqual(text.splitlines()[-1], "[INCODA-END]")
            # Within the pack section there is exactly one terminator:
            # the final line.
            pack_section = text.splitlines()[len(self.slot0_bytes.decode("utf-8").splitlines()):]
            self.assertEqual(pack_section.count("[INCODA-END]"), 1)

    def test_stdout_metadata_matches_file_hashes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            proc, out_path = self.compose_to_file(tmpdir)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            meta = json.loads(proc.stdout.decode("utf-8"))
            self.assertEqual(meta["schema"], "mogos.star-incoda-composed/1")
            self.assertEqual(meta["slug"], SLUG)
            self.assertEqual(meta["slot0_sha256"], sha256_hex(self.slot0_bytes))
            self.assertEqual(meta["slot1_sha256"], sha256_hex(self.pack_bytes))
            composed = out_path.read_bytes()
            self.assertEqual(meta["composed_sha256"], sha256_hex(composed))
            self.assertEqual(meta["out_path"], str(out_path))

    def test_print_bytes_mode_matches_file_output(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            proc_file, out_path = self.compose_to_file(tmpdir)
            self.assertEqual(proc_file.returncode, 0, proc_file.stderr)
            proc = run_compose_star(["--print-bytes"], out_path=None)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, out_path.read_bytes())
            self.assertEqual(proc.stdout, self.expected)

    def test_unknown_slug_fails_without_creating_output(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = pathlib.Path(tmpdir) / "must-not-exist.md"
            proc = subprocess.run(
                [
                    sys.executable, str(TOOL), "compose-star",
                    "--slug", "slug-that-does-not-exist",
                    "--out", str(out_path),
                    "--root", str(ROOT),
                ],
                capture_output=True, timeout=RUN_TIMEOUT, check=False,
            )
            self.assertEqual(proc.returncode, 2, proc.stdout)
            self.assertIn(b"unknown incoda slug", proc.stderr)
            self.assertFalse(out_path.exists())

    def test_temp_outputs_are_cleaned_up(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            proc, out_path = self.compose_to_file(tmp.name)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(out_path.is_file())
        finally:
            tmp.cleanup()
        self.assertFalse(out_path.exists())
        self.assertFalse(pathlib.Path(tmp.name).exists())


if __name__ == "__main__":
    unittest.main()
