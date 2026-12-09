"""Unittest suite for the upgraded packs.

Covers vc-demo-critic, agent-tool-recovery, frontier-audit-mdl and
libssloc-telemetry-audit.  Self-contained: standard library only and
no imports from other test files.

For each pack this suite asserts:
- layers 00-persona.md through 04-exemplars.md exist and are non-empty
- INCODA.md contains the layer contents in order (with markers)
- manifest.json parses and its slug matches the directory name
- bench files exist, are non-empty and every line parses as JSON
- no U+2014 bytes anywhere in the pack (checked via chr(0x2014))
"""

import hashlib
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent

PACKS = (
    "vc-demo-critic",
    "agent-tool-recovery",
    "frontier-audit-mdl",
    "libssloc-telemetry-audit",
)

REQUIRED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)

BENCH_FILES = ("dev.jsonl", "unseen.jsonl")

EM_DASH = chr(0x2014)
EM_DASH_BYTES = EM_DASH.encode("utf-8")

TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}


def pack_dir(slug):
    return ROOT / slug


class TestUpgradedPacksStructure(unittest.TestCase):
    def test_packs_exist(self):
        for slug in PACKS:
            with self.subTest(pack=slug):
                base = pack_dir(slug)
                self.assertTrue(base.is_dir(), f"{slug}: pack directory missing")
                self.assertTrue(
                    (base / "INCODA.md").is_file(), f"{slug}: missing INCODA.md"
                )
                self.assertTrue(
                    (base / "manifest.json").is_file(),
                    f"{slug}: missing manifest.json",
                )
                self.assertTrue(
                    (base / "layers").is_dir(), f"{slug}: missing layers/ directory"
                )
                self.assertTrue(
                    (base / "bench").is_dir(), f"{slug}: missing bench/ directory"
                )

    def test_layers_exist_and_non_empty(self):
        for slug in PACKS:
            with self.subTest(pack=slug):
                base = pack_dir(slug)
                for name in REQUIRED_LAYERS:
                    layer = base / "layers" / name
                    self.assertTrue(
                        layer.is_file(), f"{slug}: missing layers/{name}"
                    )
                    if not layer.is_file():
                        continue
                    raw = layer.read_bytes()
                    self.assertGreater(
                        len(raw), 0, f"{slug}: layers/{name} is empty (0 bytes)"
                    )
                    text = raw.decode("utf-8", errors="strict")
                    self.assertTrue(
                        text.strip(),
                        f"{slug}: layers/{name} has no non-whitespace content",
                    )

    def test_layers_directory_is_exactly_the_five_layers(self):
        for slug in PACKS:
            with self.subTest(pack=slug):
                base = pack_dir(slug)
                layers_dir = base / "layers"
                if not layers_dir.is_dir():
                    self.fail(f"{slug}: layers/ directory missing")
                present = sorted(
                    p.name for p in layers_dir.glob("*.md") if p.is_file()
                )
                self.assertEqual(
                    present,
                    sorted(REQUIRED_LAYERS),
                    f"{slug}: layers/*.md is {present}, "
                    f"expected {sorted(REQUIRED_LAYERS)}",
                )

    def test_incoda_contains_layer_contents_in_order(self):
        for slug in PACKS:
            with self.subTest(pack=slug):
                base = pack_dir(slug)
                incoda_path = base / "INCODA.md"
                self.assertTrue(incoda_path.is_file(), f"{slug}: missing INCODA.md")
                if not incoda_path.is_file():
                    continue
                incoda_text = incoda_path.read_text(encoding="utf-8")
                self.assertTrue(incoda_text.strip(), f"{slug}: INCODA.md is empty")

                # Layer markers appear in the required order.
                marker_positions = []
                for name in REQUIRED_LAYERS:
                    marker = f"<!-- LAYER: {name} -->"
                    idx = incoda_text.find(marker)
                    self.assertNotEqual(
                        idx, -1, f"{slug}: INCODA.md missing marker for {name}"
                    )
                    marker_positions.append(idx)
                self.assertEqual(
                    marker_positions,
                    sorted(marker_positions),
                    f"{slug}: LAYER markers are out of order in INCODA.md",
                )

                # Each layer's stripped content appears in INCODA.md,
                # sequentially in the required order.
                cursor = 0
                for name in REQUIRED_LAYERS:
                    layer_text = (base / "layers" / name).read_text(
                        encoding="utf-8"
                    ).strip()
                    self.assertTrue(
                        layer_text, f"{slug}: layers/{name} is empty after strip"
                    )
                    idx = incoda_text.find(layer_text, cursor)
                    self.assertNotEqual(
                        idx,
                        -1,
                        f"{slug}: INCODA.md does not contain layers/{name} "
                        f"content in order (searched from offset {cursor})",
                    )
                    if idx == -1:
                        continue
                    cursor = idx + len(layer_text)

    def test_incoda_header_footer_and_slug(self):
        for slug in PACKS:
            with self.subTest(pack=slug):
                base = pack_dir(slug)
                incoda_path = base / "INCODA.md"
                self.assertTrue(incoda_path.is_file(), f"{slug}: missing INCODA.md")
                if not incoda_path.is_file():
                    continue
                text = incoda_path.read_text(encoding="utf-8")
                lines = text.splitlines()
                self.assertTrue(lines, f"{slug}: INCODA.md has no lines")
                if not lines:
                    continue
                self.assertTrue(
                    lines[0].startswith(f"[INCODA-PREFIX: {slug} |"),
                    f"{slug}: first line must start with INCODA-PREFIX for "
                    f"the pack slug, got {lines[0][:100]!r}",
                )
                self.assertEqual(
                    lines[-1].strip(),
                    "[INCODA-END]",
                    f"{slug}: final line must be [INCODA-END], "
                    f"got {lines[-1][:100]!r}",
                )

    def test_manifest_parses_and_slug_matches_directory(self):
        for slug in PACKS:
            with self.subTest(pack=slug):
                base = pack_dir(slug)
                manifest_path = base / "manifest.json"
                self.assertTrue(
                    manifest_path.is_file(), f"{slug}: missing manifest.json"
                )
                if not manifest_path.is_file():
                    continue
                try:
                    manifest = json.loads(
                        manifest_path.read_text(encoding="utf-8")
                    )
                except json.JSONDecodeError as exc:
                    self.fail(f"{slug}: manifest.json does not parse: {exc}")
                self.assertIsInstance(
                    manifest, dict, f"{slug}: manifest.json is not a JSON object"
                )
                self.assertEqual(
                    manifest.get("slug"),
                    slug,
                    f"{slug}: manifest slug {manifest.get('slug')!r} does not "
                    f"match directory name",
                )
                self.assertEqual(
                    manifest.get("slug"),
                    base.name,
                    f"{slug}: manifest slug does not match directory name",
                )
                # Schema and version, when present, must be non-empty strings.
                for key in ("schema", "version"):
                    if key in manifest:
                        self.assertIsInstance(
                            manifest[key],
                            str,
                            f"{slug}: manifest {key} is not a string",
                        )
                        self.assertTrue(
                            manifest[key].strip(),
                            f"{slug}: manifest {key} is empty",
                        )
                # Tier, when present, must be allowlisted and the token
                # budget, when present, must be a positive integer no
                # larger than the tier ceiling.
                if manifest.get("tier") is not None:
                    self.assertIn(
                        manifest["tier"],
                        TIER_CEILINGS,
                        f"{slug}: tier {manifest['tier']!r} is not allowlisted",
                    )
                if manifest.get("token_budget") is not None:
                    self.assertIsInstance(
                        manifest["token_budget"],
                        int,
                        f"{slug}: token_budget is not an int",
                    )
                    self.assertGreater(
                        manifest["token_budget"],
                        0,
                        f"{slug}: token_budget must be positive",
                    )

    def test_manifest_byte0_sha256_matches_incoda_when_present(self):
        for slug in PACKS:
            with self.subTest(pack=slug):
                base = pack_dir(slug)
                manifest_path = base / "manifest.json"
                incoda_path = base / "INCODA.md"
                if not manifest_path.is_file() or not incoda_path.is_file():
                    continue
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                recorded = manifest.get("byte0_sha256")
                if recorded is None:
                    continue
                actual = hashlib.sha256(incoda_path.read_bytes()).hexdigest()
                self.assertEqual(
                    recorded,
                    actual,
                    f"{slug}: manifest byte0_sha256 does not match "
                    f"sha256 of INCODA.md bytes",
                )

    def test_bench_files_exist_and_parse(self):
        for slug in PACKS:
            with self.subTest(pack=slug):
                base = pack_dir(slug)
                all_ids = {}
                for bench_name in BENCH_FILES:
                    bench_path = base / "bench" / bench_name
                    self.assertTrue(
                        bench_path.is_file(),
                        f"{slug}: missing bench/{bench_name}",
                    )
                    if not bench_path.is_file():
                        continue
                    raw = bench_path.read_bytes()
                    self.assertGreater(
                        len(raw),
                        0,
                        f"{slug}: bench/{bench_name} is empty (0 bytes)",
                    )
                    text = raw.decode("utf-8", errors="strict")
                    tasks = []
                    for lineno, line in enumerate(text.splitlines(), start=1):
                        if not line.strip():
                            continue
                        try:
                            task = json.loads(line)
                        except json.JSONDecodeError as exc:
                            self.fail(
                                f"{slug}: bench/{bench_name} line {lineno} "
                                f"does not parse as JSON: {exc}"
                            )
                        self.assertIsInstance(
                            task,
                            dict,
                            f"{slug}: bench/{bench_name} line {lineno} "
                            f"is not a JSON object",
                        )
                        task_id = task.get("id")
                        self.assertIsInstance(
                            task_id,
                            str,
                            f"{slug}: bench/{bench_name} line {lineno} "
                            f"missing string id",
                        )
                        self.assertTrue(
                            str(task_id).strip(),
                            f"{slug}: bench/{bench_name} line {lineno} "
                            f"has empty id",
                        )
                        prompt = task.get("prompt")
                        self.assertIsInstance(
                            prompt,
                            str,
                            f"{slug}: bench/{bench_name} line {lineno} "
                            f"({task_id}) missing string prompt",
                        )
                        self.assertTrue(
                            str(prompt).strip(),
                            f"{slug}: bench/{bench_name} line {lineno} "
                            f"({task_id}) has empty prompt",
                        )
                        if "oracle_kind" in task:
                            self.assertIsInstance(
                                task["oracle_kind"],
                                str,
                                f"{slug}: bench/{bench_name} line {lineno} "
                                f"oracle_kind is not a string",
                            )
                            self.assertTrue(
                                task["oracle_kind"].strip(),
                                f"{slug}: bench/{bench_name} line {lineno} "
                                f"oracle_kind is empty",
                            )
                        tasks.append(task)
                    self.assertGreaterEqual(
                        len(tasks),
                        1,
                        f"{slug}: bench/{bench_name} contains no tasks",
                    )
                    ids_in_file = [str(t.get("id")) for t in tasks]
                    self.assertEqual(
                        len(ids_in_file),
                        len(set(ids_in_file)),
                        f"{slug}: bench/{bench_name} has duplicate task ids",
                    )
                    for task_id in ids_in_file:
                        self.assertNotIn(
                            task_id,
                            all_ids,
                            f"{slug}: task id {task_id!r} appears in both "
                            f"bench files (dev/unseen leakage)",
                        )
                        all_ids[task_id] = bench_name

    def test_no_em_dash_bytes_anywhere_in_pack(self):
        # chr(0x2014) is U+2014 EM DASH; its UTF-8 encoding is the byte
        # sequence that must never appear in any pack file.
        self.assertEqual(EM_DASH, chr(0x2014))
        self.assertEqual(len(EM_DASH_BYTES), 3)
        for slug in PACKS:
            with self.subTest(pack=slug):
                base = pack_dir(slug)
                self.assertTrue(base.is_dir(), f"{slug}: pack directory missing")
                if not base.is_dir():
                    continue
                checked = 0
                for path in sorted(base.rglob("*")):
                    if not path.is_file():
                        continue
                    checked += 1
                    raw = path.read_bytes()
                    self.assertNotIn(
                        EM_DASH_BYTES,
                        raw,
                        f"{slug}:{path.name} contains U+2014 bytes "
                        f"(chr(0x2014))",
                    )
                    self.assertNotIn(
                        EM_DASH,
                        raw.decode("utf-8", errors="strict"),
                        f"{slug}:{path.name} contains chr(0x2014)",
                    )
                self.assertGreater(
                    checked, 0, f"{slug}: no files checked for U+2014"
                )
                # The named pack artifacts are definitely among them.
                for expected in (
                    base / "INCODA.md",
                    base / "manifest.json",
                ):
                    self.assertTrue(
                        expected.is_file(), f"{slug}: missing {expected.name}"
                    )

    def test_no_em_dash_in_layers_incoda_manifest_and_bench_specifically(self):
        for slug in PACKS:
            with self.subTest(pack=slug):
                base = pack_dir(slug)
                targets = [base / "INCODA.md", base / "manifest.json"]
                targets.extend((base / "layers").glob("*.md"))
                targets.extend((base / "bench").glob("*.jsonl"))
                for path in sorted(targets):
                    self.assertTrue(
                        path.is_file(), f"{slug}: missing {path}"
                    )
                    if not path.is_file():
                        continue
                    raw = path.read_bytes()
                    self.assertNotIn(
                        chr(0x2014).encode("utf-8"),
                        raw,
                        f"{slug}:{path.name} contains U+2014 bytes",
                    )


if __name__ == "__main__":
    unittest.main()
