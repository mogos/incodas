"""Em-dash refusal tests: U+2014 must never appear in pack artifacts.

Fence layers, all self-contained in this file (stdlib only, no imports
from other test files):

1. Repository scan: every discovered pack INCODA.md, layers/*.md,
   manifest.json and bench/*.jsonl is scanned at the raw byte and raw
   text level for U+2014. This mirrors tools/incodafab.py validate_pack
   and the gate.sh grep on the UTF-8 byte sequence for U+2014.
2. Synthetic detector tests: a test-local scan helper run against
   tempfile files must flag text containing U+2014 and must pass plain
   hyphen-minus and en-dash text.
3. Tool probe: tools/incodafab.py validate is invoked against a
   temp-mirror synthetic pack. Only if the tool supports temp-root
   invocation (--root in validate --help) is rejection of a pack
   containing U+2014 asserted; otherwise these tests skip and layer 1
   is the fence. The tool does support --root, so rejection is asserted
   for INCODA.md, manifest.json, bench and layers surfaces, with a
   clean synthetic pack as positive control.

Note: this source file itself contains no literal U+2014 character.
Every reference uses the "\\u2014" escape or chr(0x2014), so the raw
byte scan of the repository (and gate.sh) stays clean.
"""

import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

EM_DASH = "\u2014"
EM_DASH_UTF8 = EM_DASH.encode("utf-8")
EN_DASH = "\u2013"
MINUS_SIGN = "\u2212"
HYPHEN_MINUS = "-"

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL_PATH = REPO_ROOT / "tools" / "incodafab.py"

# Mirror of incodafab.SKIP_DIRS plus tests, used only for pack discovery.
SKIP_DIRS = {
    ".git",
    "tools",
    "__pycache__",
    ".github",
    "docs",
    "_star",
    "sidora",
    "evals",
    "tests",
}

REQUIRED_5_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)

SYNTHETIC_SLUG = "synthetic-pack"


def find_em_dashes_in_text(text):
    """Return [(line_number, column_number), ...] for each U+2014 in text.

    Line and column numbers are both 1-based. Only the exact character
    U+2014 matches: hyphen-minus (U+002D), en-dash (U+2013) and the
    minus sign (U+2212) are not flagged.
    """
    hits = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        start = 0
        while True:
            idx = line.find(EM_DASH, start)
            if idx < 0:
                break
            hits.append((line_number, idx + 1))
            start = idx + len(EM_DASH)
    return hits


def scan_file(path):
    """Scan one file, returning [(line, column), ...] for U+2014 hits.

    Detection is driven by the raw UTF-8 byte sequence so it works even
    if the file is not cleanly decodable; positions come from the text
    decoded with replacement characters.
    """
    data = pathlib.Path(path).read_bytes()
    if EM_DASH_UTF8 not in data:
        return []
    text = data.decode("utf-8", errors="replace")
    hits = find_em_dashes_in_text(text)
    if hits:
        return hits
    # Byte sequence present but text search found nothing (should not
    # happen for valid UTF-8); report a synthetic position rather than
    # silently passing.
    return [(1, 1)]


def scan_paths(paths):
    """Return {path: hits} restricted to files with at least one hit."""
    found = {}
    for path in paths:
        hits = scan_file(path)
        if hits:
            found[pathlib.Path(path)] = hits
    return found


def discover_packs(root):
    """Discover pack dirs the same way incodafab.discover_packs does."""
    packs = []
    for child in sorted(pathlib.Path(root).iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "INCODA.md").exists() or (child / "manifest.json").exists():
            packs.append(child)
    return packs


def collect_pack_files(root):
    """Collect (pack, category, path) for every scannable pack file."""
    collected = []
    for pack in discover_packs(root):
        incoda = pack / "INCODA.md"
        if incoda.exists():
            collected.append((pack, "INCODA.md", incoda))
        manifest = pack / "manifest.json"
        if manifest.exists():
            collected.append((pack, "manifest.json", manifest))
        layers_dir = pack / "layers"
        if layers_dir.is_dir():
            for layer_file in sorted(layers_dir.glob("*.md")):
                if layer_file.is_file():
                    collected.append((pack, "layers/*.md", layer_file))
        bench_dir = pack / "bench"
        if bench_dir.is_dir():
            for bench_file in sorted(bench_dir.glob("*.jsonl")):
                if bench_file.is_file():
                    collected.append((pack, "bench/*.jsonl", bench_file))
    return collected


def est_tokens(data):
    return max(1, (len(data) + 3) // 4)


def compile_layers_text(layer_texts):
    """Replicate incodafab.compile_layers_bytes text assembly."""
    parts = [
        f"[INCODA-PREFIX: {SYNTHETIC_SLUG} | v1.0.0 | tier=micro | "
        "IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
    ]
    for name in sorted(layer_texts):
        parts.append(f"\n<!-- LAYER: {name} -->\n{layer_texts[name].strip()}")
    parts.append("\n[INCODA-END]")
    return ("\n".join(parts).rstrip("\n") + "\n").encode("utf-8")


def synthetic_layer_texts():
    return {
        "00-persona.md": "Synthetic persona text for detector tests.\n",
        "01-rules.md": "Synthetic rule text with a plain hyphen - dash.\n",
        "02-skills.md": "Synthetic skill text.\n",
        "03-tools-scripts.md": "Synthetic tooling text.\n",
        "04-exemplars.md": "Synthetic exemplar text.\n",
    }


def synthetic_incoda_text():
    return (
        f"[INCODA-PREFIX: {SYNTHETIC_SLUG} | v1.0.0 | tier=micro | "
        "IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]\n"
        "Synthetic pack body with a plain hyphen - dash only.\n"
        "[INCODA-END]\n"
    )


def write_bench_files(pack_dir):
    bench_dir = pack_dir / "bench"
    bench_dir.mkdir(parents=True, exist_ok=True)
    splits = {
        "dev.jsonl": [
            {"id": "synth-dev-01", "prompt": "Write a helper that adds two integers.", "oracle_kind": "python_exec"},
            {"id": "synth-dev-02", "prompt": "Write a helper that reverses a string.", "oracle_kind": "python_exec"},
        ],
        "unseen.jsonl": [
            {"id": "synth-unseen-01", "prompt": "Compute the sum of an integer list.", "oracle_kind": "python_exec"},
            {"id": "synth-unseen-02", "prompt": "Count vowels in a supplied phrase.", "oracle_kind": "python_exec"},
        ],
    }
    for name, tasks in splits.items():
        text = "".join(json.dumps(task) + "\n" for task in tasks)
        (bench_dir / name).write_text(text, encoding="utf-8")


def build_synthetic_pack(root, layered=False):
    """Write a minimal but fully valid synthetic pack under root.

    Returns the pack directory. With layered=True the pack carries the
    required 5 layers and INCODA.md is their canonical compilation, so
    the clean pack validates.
    """
    pack_dir = pathlib.Path(root) / SYNTHETIC_SLUG
    pack_dir.mkdir(parents=True, exist_ok=True)
    layers_sha = None
    if layered:
        layer_texts = synthetic_layer_texts()
        layers_dir = pack_dir / "layers"
        layers_dir.mkdir(parents=True, exist_ok=True)
        for name, text in layer_texts.items():
            (layers_dir / name).write_text(text, encoding="utf-8")
        incoda_bytes = compile_layers_text(layer_texts)
        layers_sha = hashlib.sha256(incoda_bytes).hexdigest()
    else:
        incoda_bytes = synthetic_incoda_text().encode("utf-8")
    (pack_dir / "INCODA.md").write_bytes(incoda_bytes)
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": SYNTHETIC_SLUG,
        "name": "Synthetic Detector Pack",
        "version": "1.0.0",
        "tier": "micro",
        "token_budget": 2500,
        "domain": "synthetic_detector",
        "visibility": "open_cleanroom",
        "license": "MIT",
        "status": "candidate",
        "byte0_sha256": hashlib.sha256(incoda_bytes).hexdigest(),
        "actual_tokens_est": est_tokens(incoda_bytes),
    }
    if layers_sha is not None:
        manifest["layers_sha256"] = layers_sha
    (pack_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    write_bench_files(pack_dir)
    return pack_dir


def inject_em_dash(pack_dir, surface):
    """Mutate one surface of a built synthetic pack to contain U+2014."""
    pack_dir = pathlib.Path(pack_dir)
    if surface == "INCODA.md":
        target = pack_dir / "INCODA.md"
        text = target.read_text(encoding="utf-8")
        text = text.replace("[INCODA-END]", "word" + EM_DASH + "word\n[INCODA-END]")
        target.write_text(text, encoding="utf-8")
    elif surface == "manifest.json":
        target = pack_dir / "manifest.json"
        text = target.read_text(encoding="utf-8")
        text = text.replace("Synthetic Detector Pack", "Synthetic" + EM_DASH + "Detector Pack")
        target.write_text(text, encoding="utf-8")
    elif surface == "bench":
        target = pack_dir / "bench" / "dev.jsonl"
        lines = target.read_text(encoding="utf-8").splitlines()
        lines[0] = lines[0].replace("two integers", "two" + EM_DASH + "integers")
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    elif surface == "layers":
        target = pack_dir / "layers" / "01-rules.md"
        text = target.read_text(encoding="utf-8")
        target.write_text(text + "extra" + EM_DASH + "word rule.\n", encoding="utf-8")
    else:
        raise ValueError(f"unknown surface: {surface}")
    return target


def tool_supports_temp_root():
    """Probe validate --help for --root without running a validation."""
    if not TOOL_PATH.exists():
        return False
    proc = subprocess.run(
        [sys.executable, str(TOOL_PATH), "validate", "--help"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    return "--root" in (proc.stdout + proc.stderr)


def run_validate(root):
    return subprocess.run(
        [sys.executable, str(TOOL_PATH), "validate", "--root", str(root), "--min-packs", "1"],
        capture_output=True,
        text=True,
        timeout=120,
    )


class RepositoryEmDashScanTests(unittest.TestCase):
    """Layer 1: the repository itself must contain zero U+2014."""

    def test_repo_root_has_tool(self):
        self.assertTrue(TOOL_PATH.exists(), f"missing tool: {TOOL_PATH}")
        self.assertTrue((REPO_ROOT / "tests").is_dir())

    def test_pack_discovery_is_nonvacuous(self):
        packs = discover_packs(REPO_ROOT)
        self.assertGreaterEqual(
            len(packs), 10,
            f"pack discovery looks vacuous: only {len(packs)} packs under {REPO_ROOT}",
        )
        collected = collect_pack_files(REPO_ROOT)
        self.assertGreater(len(collected), 100)
        counts = {}
        for _pack, category, _path in collected:
            counts[category] = counts.get(category, 0) + 1
        for category in ("INCODA.md", "manifest.json", "layers/*.md", "bench/*.jsonl"):
            self.assertGreater(
                counts.get(category, 0), 0,
                f"scan category {category} is empty; discovery is broken",
            )
        # Every discovered pack must contribute its INCODA.md and manifest.
        by_pack = {}
        for pack, category, _path in collected:
            by_pack.setdefault(pack, set()).add(category)
        for pack in packs:
            self.assertIn("INCODA.md", by_pack.get(pack, set()), f"{pack} has no INCODA.md in scan set")
            self.assertIn("manifest.json", by_pack.get(pack, set()), f"{pack} has no manifest.json in scan set")

    def test_no_em_dash_in_any_pack_file(self):
        collected = collect_pack_files(REPO_ROOT)
        self.assertTrue(collected, "no pack files collected; scan would be vacuous")
        paths = [path for _pack, _category, path in collected]
        found = scan_paths(paths)
        details = []
        for path in sorted(found):
            for line, col in found[path]:
                try:
                    rel = path.relative_to(REPO_ROOT)
                except ValueError:
                    rel = path
                details.append(f"{rel}:{line}:{col}")
        self.assertEqual(
            found, {},
            "U+2014 em dash found in pack files:\n" + "\n".join(details),
        )

    def test_no_em_dash_raw_bytes_in_pack_files(self):
        # Byte-level cross-check mirroring gate.sh: raw scan must agree.
        collected = collect_pack_files(REPO_ROOT)
        offenders = []
        for _pack, _category, path in collected:
            if EM_DASH_UTF8 in path.read_bytes():
                offenders.append(str(path.relative_to(REPO_ROOT)))
        self.assertEqual(
            offenders, [],
            "raw U+2014 UTF-8 bytes found in: " + ", ".join(offenders),
        )

    def test_each_pack_file_checked_individually(self):
        # Per-file subTests so a future hit names the exact file.
        collected = collect_pack_files(REPO_ROOT)
        for _pack, category, path in collected:
            with self.subTest(category=category, path=str(path.relative_to(REPO_ROOT))):
                self.assertEqual(scan_file(path), [], f"U+2014 in {path.relative_to(REPO_ROOT)}")


class SyntheticDetectorTests(unittest.TestCase):
    """Layer 2: local detector behavior on tempfile files."""

    def write_temp(self, directory, name, text=None, data=None):
        target = pathlib.Path(directory) / name
        if data is not None:
            target.write_bytes(data)
        else:
            target.write_text(text, encoding="utf-8")
        return target

    def test_flags_em_dash_between_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = self.write_temp(tmp, "a.md", text="alpha" + EM_DASH + "beta\n")
            hits = scan_file(target)
            self.assertEqual(hits, [(1, 6)])

    def test_flags_em_dash_alone_and_at_edges(self):
        cases = [
            (EM_DASH + "\n", [(1, 1)]),
            ("lead" + EM_DASH + "\n", [(1, 5)]),
            (EM_DASH + "tail\n", [(1, 1)]),
            ("x " + EM_DASH + " y\n", [(1, 3)]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for idx, (text, expected) in enumerate(cases):
                with self.subTest(case=idx):
                    target = self.write_temp(tmp, f"edge{idx}.md", text=text)
                    self.assertEqual(scan_file(target), expected)

    def test_flags_em_dash_on_later_lines_with_positions(self):
        text = "clean line one\nclean - hyphen line\nbad " + EM_DASH + " here\nafter " + EM_DASH + EM_DASH + " double\n"
        with tempfile.TemporaryDirectory() as tmp:
            target = self.write_temp(tmp, "multi.md", text=text)
            self.assertEqual(scan_file(target), [(3, 5), (4, 7), (4, 8)])
            self.assertEqual(find_em_dashes_in_text(text), [(3, 5), (4, 7), (4, 8)])

    def test_flags_em_dash_from_raw_utf8_bytes(self):
        data = b"prefix " + EM_DASH_UTF8 + b" suffix\n"
        with tempfile.TemporaryDirectory() as tmp:
            target = self.write_temp(tmp, "bytes.md", data=data)
            self.assertTrue(scan_file(target))
            self.assertIn(EM_DASH_UTF8, target.read_bytes())

    def test_passes_plain_hyphen_minus(self):
        text = (
            "a well-known hyphen-minus compound\n"
            "ranges 1-3 and negative -42 degrees\n"
            "--double hyphen-- and trailing-\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            target = self.write_temp(tmp, "hyphen.md", text=text)
            self.assertEqual(scan_file(target), [])
            self.assertEqual(find_em_dashes_in_text(text), [])

    def test_passes_en_dash(self):
        text = "pages 10" + EN_DASH + "20 termed en-dash range\n"
        with tempfile.TemporaryDirectory() as tmp:
            target = self.write_temp(tmp, "endash.md", text=text)
            self.assertEqual(scan_file(target), [])
            self.assertEqual(find_em_dashes_in_text(text), [])

    def test_passes_empty_and_plain_ascii(self):
        cases = ["", "\n", "plain ascii text with no dashes at all.\n", "   \n\t\n"]
        with tempfile.TemporaryDirectory() as tmp:
            for idx, text in enumerate(cases):
                with self.subTest(case=idx):
                    target = self.write_temp(tmp, f"plain{idx}.md", text=text)
                    self.assertEqual(scan_file(target), [])

    def test_passes_other_dash_like_minus_sign(self):
        # Only U+2014 is forbidden; U+2212 minus sign must not be flagged.
        text = "temperature change " + MINUS_SIGN + "5 degrees\n"
        with tempfile.TemporaryDirectory() as tmp:
            target = self.write_temp(tmp, "minus.md", text=text)
            self.assertEqual(scan_file(target), [])

    def test_hyphen_and_en_dash_file_still_clean_after_em_dash_removed(self):
        # Differential check: same content, only the U+2014 differs.
        clean = "one - two " + EN_DASH + " three\n"
        dirty = "one - two " + EN_DASH + " three " + EM_DASH + " four\n"
        with tempfile.TemporaryDirectory() as tmp:
            clean_path = self.write_temp(tmp, "clean.md", text=clean)
            dirty_path = self.write_temp(tmp, "dirty.md", text=dirty)
            self.assertEqual(scan_file(clean_path), [])
            self.assertEqual(len(scan_file(dirty_path)), 1)


class IncodafabToolProbeTests(unittest.TestCase):
    """Layer 3: validate itself rejects a temp-mirror pack with U+2014.

    Only asserted when the tool supports temp-root invocation; that
    support is probed via validate --help. When unsupported, each test
    skips and the repository scan (layer 1) remains the fence.
    """

    @classmethod
    def setUpClass(cls):
        cls.supported = tool_supports_temp_root()

    def require_temp_root_support(self):
        if not TOOL_PATH.exists():
            self.skipTest("tools/incodafab.py not present")
        if not self.supported:
            self.skipTest("incodafab validate does not support --root temp invocation")

    def test_tool_supports_temp_root_invocation(self):
        if not TOOL_PATH.exists():
            self.skipTest("tools/incodafab.py not present")
        proc = subprocess.run(
            [sys.executable, str(TOOL_PATH), "validate", "--help"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        combined = proc.stdout + proc.stderr
        if "--root" not in combined:
            self.skipTest("validate --help has no --root; temp-root probe unsupported")
        self.assertIn("--root", combined)

    def test_clean_synthetic_pack_validates(self):
        self.require_temp_root_support()
        with tempfile.TemporaryDirectory() as tmp:
            build_synthetic_pack(tmp, layered=False)
            proc = run_validate(tmp)
            self.assertEqual(
                proc.returncode, 0,
                f"clean synthetic pack must validate; stdout={proc.stdout!r} stderr={proc.stderr!r}",
            )

    def test_clean_layered_synthetic_pack_validates(self):
        self.require_temp_root_support()
        with tempfile.TemporaryDirectory() as tmp:
            build_synthetic_pack(tmp, layered=True)
            proc = run_validate(tmp)
            self.assertEqual(
                proc.returncode, 0,
                f"clean layered synthetic pack must validate; stdout={proc.stdout!r} stderr={proc.stderr!r}",
            )

    def assert_tool_rejects_em_dash(self, surface, layered=False, extra_stderr_needle=None):
        self.require_temp_root_support()
        with tempfile.TemporaryDirectory() as tmp:
            pack_dir = build_synthetic_pack(tmp, layered=layered)
            inject_em_dash(pack_dir, surface)
            # Sanity: the local detector agrees the injected file is dirty.
            victim = {
                "INCODA.md": pack_dir / "INCODA.md",
                "manifest.json": pack_dir / "manifest.json",
                "bench": pack_dir / "bench" / "dev.jsonl",
                "layers": pack_dir / "layers" / "01-rules.md",
            }[surface]
            self.assertTrue(scan_file(victim), f"injection into {surface} did not take")
            proc = run_validate(tmp)
            combined = proc.stdout + proc.stderr
            self.assertNotEqual(
                proc.returncode, 0,
                f"validate must reject U+2014 in {surface}; stdout={proc.stdout!r}",
            )
            self.assertIn("U+2014", combined, f"rejection must name U+2014 for {surface}: {combined!r}")
            self.assertIn(SYNTHETIC_SLUG, combined)
            if extra_stderr_needle:
                self.assertIn(extra_stderr_needle, combined)

    def test_validate_rejects_em_dash_in_incoda(self):
        self.assert_tool_rejects_em_dash("INCODA.md", layered=False, extra_stderr_needle="INCODA.md")

    def test_validate_rejects_em_dash_in_manifest(self):
        self.assert_tool_rejects_em_dash("manifest.json", layered=False, extra_stderr_needle="manifest.json")

    def test_validate_rejects_em_dash_in_bench(self):
        self.assert_tool_rejects_em_dash("bench", layered=False, extra_stderr_needle="bench/dev.jsonl")

    def test_validate_rejects_em_dash_in_layer(self):
        self.assert_tool_rejects_em_dash("layers", layered=True, extra_stderr_needle="layers/01-rules.md")


if __name__ == "__main__":
    unittest.main()
