"""Leakage fencing tests for committed InCoDa pack artifacts.

Self-contained stdlib-only suite. It mirrors the pack discovery rules of
tools/incodafab.py without importing it or any other test module.

Probe notes (verified against the currently valid packs, for example
elite-swe-systems-architect):
- Documented bare tokens such as a backticked `/root` or `/home` with no
  trailing slash and no user segment are legitimate prose, not leaks.
- A documented scratch example such as a /data/tmp path and a documented
  verifier path such as /tmp/verify_contract.py are legitimate prose.
- A leak is an actual workspace absolute path derived from the repo root,
  a `/root/` path, or a home-directory path (`/home/<user>/` or the real
  home directory string). Those precise forms are what is asserted absent.
- compose-star prints a JSON meta receipt on stdout whose out_path field
  legitimately echoes the caller supplied output path. The composed file
  bytes are the artifact under test, so leak assertions apply to the file.
"""

import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
INCODAFAB = ROOT / "tools" / "incodafab.py"
SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals", "tests"}
HOME_USER_RE = re.compile(r"/home/[A-Za-z0-9._-]+/")


def _workspace_candidates():
    candidates = {str(ROOT)}
    try:
        candidates.add(str(pathlib.Path(__file__).absolute().parent.parent))
    except OSError:
        pass
    candidates.discard("/")
    candidates.discard("")
    return sorted(candidates)


def _home_candidates():
    candidates = set()
    try:
        candidates.add(str(pathlib.Path.home()))
    except Exception:
        pass
    candidates.discard("/")
    candidates.discard("")
    return sorted(candidates)


def discover_packs():
    packs = []
    for child in sorted(ROOT.iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "INCODA.md").exists() or (child / "manifest.json").exists():
            packs.append(child)
    return packs


def committed_artifacts(pack):
    artifacts = []
    for rel in ("INCODA.md", "manifest.json"):
        path = pack / rel
        if path.is_file():
            artifacts.append(path)
    layers_dir = pack / "layers"
    if layers_dir.is_dir():
        artifacts.extend(sorted(p for p in layers_dir.glob("*.md") if p.is_file()))
    for name in ("dev.jsonl", "unseen.jsonl"):
        path = pack / "bench" / name
        if path.is_file():
            artifacts.append(path)
    return artifacts


def find_leaks(text):
    """Return leak descriptions for precise leaked-path forms in text.

    Bare documented tokens (backticked `/root` or `/home` without a trailing
    slash, `/tmp/verify_contract.py`, /data/tmp examples) intentionally do
    not match any rule here.
    """
    findings = []
    for candidate in _workspace_candidates():
        if candidate + "/" in text:
            findings.append("workspace absolute path: " + candidate)
    if "/root/" in text:
        findings.append("/root/ path")
    for candidate in _home_candidates():
        if candidate + "/" in text:
            findings.append("home directory path: " + candidate)
    match = HOME_USER_RE.search(text)
    if match:
        findings.append("home directory path: " + match.group(0))
    return findings


class TestLeakageFencing(unittest.TestCase):
    def test_documented_bare_tokens_do_not_false_positive(self):
        self.assertTrue(INCODAFAB.is_file(), "tools/incodafab.py not found at " + str(INCODAFAB))
        packs = discover_packs()
        self.assertGreaterEqual(len(packs), 20, "expected at least 20 discovered packs")

        legitimate_samples = [
            "grep output artifacts for leaked local paths (`/app`, `/tmp`, `/root`, `/home`, private module names)",
            "Write a short standalone verifier (e.g. `/tmp/verify_contract.py`)",
            "documented scratch example: /data/tmp/example-output.json",
            "documented scratch dir written as /data/tmp/ with a trailing slash",
        ]
        for sample in legitimate_samples:
            findings = find_leaks(sample)
            self.assertEqual(findings, [], "legitimate sample flagged as leak: " + repr(sample))

        real_leak_samples = [
            str(ROOT) + "/elite-swe-systems-architect/INCODA.md",
            "/root/.cache/example/file",
            "/home/exampleuser/project/secret.txt",
        ]
        home = _home_candidates()
        if home:
            real_leak_samples.append(home[0] + "/project/secret.txt")
        for sample in real_leak_samples:
            findings = find_leaks(sample)
            self.assertTrue(findings, "real leak sample not detected: " + repr(sample))

        # The probe sample from a currently valid pack behaves the same against
        # its real committed INCODA.md content, where present.
        elite = ROOT / "elite-swe-systems-architect" / "INCODA.md"
        if elite.is_file():
            elite_text = elite.read_text(encoding="utf-8")
            self.assertEqual(find_leaks(elite_text), [], "elite pack INCODA.md flagged as leaking")

    def test_no_workspace_or_home_leak_in_committed_artifacts(self):
        packs = discover_packs()
        self.assertGreaterEqual(len(packs), 20, "expected at least 20 discovered packs")
        checked_files = 0
        failures = []
        for pack in packs:
            for artifact in committed_artifacts(pack):
                checked_files += 1
                text = artifact.read_text(encoding="utf-8")
                findings = find_leaks(text)
                if findings:
                    failures.append(
                        pack.name + "/" + artifact.relative_to(pack).as_posix() + ": " + "; ".join(findings)
                    )
        self.assertGreater(checked_files, 100, "committed artifact scan covered too few files")
        self.assertEqual(failures, [], "leaked local paths in committed artifacts:\n" + "\n".join(failures))

    def test_no_raw_unseen_line_verbatim_in_incoda(self):
        packs = discover_packs()
        self.assertGreaterEqual(len(packs), 20, "expected at least 20 discovered packs")
        checked_packs = 0
        checked_lines = 0
        failures = []
        for pack in packs:
            incoda = pack / "INCODA.md"
            unseen = pack / "bench" / "unseen.jsonl"
            if not incoda.is_file() or not unseen.is_file():
                continue
            checked_packs += 1
            incoda_text = incoda.read_text(encoding="utf-8")
            for line_no, raw_line in enumerate(unseen.read_text(encoding="utf-8").splitlines(), 1):
                line = raw_line.strip()
                if not line:
                    continue
                checked_lines += 1
                if line in incoda_text:
                    failures.append(pack.name + " bench/unseen.jsonl:" + str(line_no))
        self.assertGreaterEqual(checked_packs, 20, "unseen verbatim scan covered too few packs")
        self.assertGreater(checked_lines, 0, "unseen verbatim scan covered no lines")
        self.assertEqual(failures, [], "raw unseen lines leaked verbatim into INCODA.md: " + ", ".join(failures))

    def test_compose_star_output_has_no_workspace_leak_and_cleans_up(self):
        self.assertTrue(INCODAFAB.is_file(), "tools/incodafab.py not found at " + str(INCODAFAB))
        tmp_dir = None
        out_path = None
        with tempfile.TemporaryDirectory(prefix="leakage_fencing_") as td:
            tmp_dir = pathlib.Path(td)
            out_path = tmp_dir / "composed.md"
            result = subprocess.run(
                [
                    sys.executable,
                    str(INCODAFAB),
                    "compose-star",
                    "--slug",
                    "elite-swe-systems-architect",
                    "--root",
                    str(ROOT),
                    "--out",
                    str(out_path),
                ],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=str(ROOT),
            )
            self.assertEqual(result.returncode, 0, "compose-star failed: " + result.stderr + result.stdout)
            meta = json.loads(result.stdout)
            self.assertEqual(meta.get("slug"), "elite-swe-systems-architect")
            self.assertTrue(out_path.is_file(), "compose-star did not write the composed output")
            composed_text = out_path.read_text(encoding="utf-8")
            self.assertTrue(composed_text.strip(), "composed output is empty")
            self.assertIn("[INCODA-END]", composed_text)
            findings = find_leaks(composed_text)
            self.assertEqual(findings, [], "composed output leaks local paths: " + "; ".join(findings))
            self.assertTrue(tmp_dir.is_dir(), "temp output dir missing during compose-star test")
        self.assertIsNotNone(tmp_dir)
        self.assertIsNotNone(out_path)
        self.assertFalse(tmp_dir.exists(), "temp output dir was not cleaned up")
        self.assertFalse(out_path.exists(), "composed temp output was not cleaned up")


if __name__ == "__main__":
    unittest.main()
