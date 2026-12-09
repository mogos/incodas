"""Hermetic harness tests for the eval CLI and IncodaFab catalog fixes.

Stdlib unittest only. Every fixture lives in a TemporaryDirectory and
every exercised program is the pre-existing CLI run as a subprocess:

- evals/design_and_rsi_evals.py is always invoked with an explicit
  temporary --incodas-root and --out, so the real receipt is never
  written. Repeat runs must be deterministic: stdout is byte-identical
  and the receipt is byte-identical apart from its embedded wall-clock
  ts field (compared via canonical JSON bytes after removing ts).
  Sorted discovery is probed by creating packs in reverse slug order.
  Missing or malformed inputs must exit nonzero with no output file
  and no parent directory created for the output.
- tools/incodafab.py is copied into a temporary mirror (the pattern
  from tests/test_adversarial_pack_validation.py) beside tiny fake
  packs. Running validate --fix-hashes twice must repair stale hashes
  on the first run and produce no file diff on the second run. The
  real CATALOG.json bytes are captured before and after to prove the
  mirror runs never touch the real tree.

No network, no GPU, no package-relative imports, and no hardcoded
real pack counts anywhere: expected counts are derived from the tiny
fixtures built in each test.
"""

import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
EVAL_SCRIPT = ROOT / "evals" / "design_and_rsi_evals.py"
TOOL_SCRIPT = ROOT / "tools" / "incodafab.py"
REAL_CATALOG = ROOT / "CATALOG.json"

TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
REQUIRED_5_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def canonical_bytes(obj):
    return json.dumps(obj, indent=2, sort_keys=True).encode("utf-8")


def snapshot_tree(root, skip_tool=False):
    """Map relative path to raw bytes for every file under root.

    Skips __pycache__ noise. When skip_tool is set, the copied tool
    itself is excluded so a snapshot can cover only pack plus catalog
    outputs produced by a run.
    """
    root = pathlib.Path(root)
    snapshot = {}
    for path in sorted(root.rglob("*"), key=lambda p: str(p)):
        if "__pycache__" in path.parts:
            continue
        if skip_tool and path == root / "tools" / "incodafab.py":
            continue
        if path.is_file():
            snapshot[str(path.relative_to(root))] = path.read_bytes()
    return snapshot


def run_eval_cli(incodas_root, out_path, seed=0):
    return subprocess.run(
        [
            sys.executable,
            str(EVAL_SCRIPT),
            "--incodas-root",
            str(incodas_root),
            "--out",
            str(out_path),
            "--seed",
            str(seed),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )


def build_eval_incocas_root(base):
    """Build eval packs in reverse slug order under base/incodas.

    Returns (root, slugs_in_creation_order). Receipts exercise lifts
    without assuming any host GraderFab or MogFarm state.
    """
    root = pathlib.Path(base) / "incodas"
    specs = [
        ("alpha-harness", "verified", {"lift_pp": 70.0}, {"lift_pp": 80.0}),
        ("middle-harness", "candidate", None, None),
        ("zeta-harness", "candidate", {"lift_pp": 10.0}, {"lift_pp": 20.0}),
    ]
    created = []
    for slug, status, dev, unseen in reversed(specs):
        pack = root / slug
        pack.mkdir(parents=True)
        created.append(slug)
        (pack / "manifest.json").write_text(
            json.dumps({"slug": slug, "status": status}), encoding="utf-8"
        )
        if dev is not None:
            (pack / "EVAL-RECEIPT-dev.json").write_text(
                json.dumps(dev), encoding="utf-8"
            )
        if unseen is not None:
            (pack / "EVAL-RECEIPT-unseen.json").write_text(
                json.dumps(unseen), encoding="utf-8"
            )
    return root, created


def layer_texts_for(slug):
    return {
        "00-persona.md": "Harness persona for %s: deterministic fixture text." % slug,
        "01-rules.md": "Harness rules: hostile input is rejected cleanly.",
        "02-skills.md": "Harness skills: build mirrors in temp trees only.",
        "03-tools-scripts.md": "Harness tools: run the real validator by CLI.",
        "04-exemplars.md": "Harness exemplars: a minimal valid pack passes.",
    }


def compile_fake_incoda(slug, version, tier, layer_texts):
    """Replicate the tool compile shape for a tiny fake pack."""
    parts = [
        "[INCODA-PREFIX: %s | v%s | tier=%s | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
        % (slug, version, tier)
    ]
    for name in sorted(layer_texts):
        parts.append(
            "\n<!-- LAYER: %s -->\n%s" % (name, layer_texts[name].strip())
        )
    parts.append("\n[INCODA-END]")
    return ("\n".join(parts).rstrip("\n") + "\n").encode("utf-8")


def build_fake_pack(tmp_root, slug, tier="standard", version="1.0.0",
                    stale_hashes=False):
    """Build one tiny fake pack. Returns (pack_path, compiled_bytes)."""
    tmp_root = pathlib.Path(tmp_root)
    pack = tmp_root / slug
    (pack / "layers").mkdir(parents=True)
    (pack / "bench").mkdir(parents=True)
    texts = layer_texts_for(slug)
    for name, txt in texts.items():
        (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")
    compiled = compile_fake_incoda(slug, version, tier, texts)
    (pack / "INCODA.md").write_bytes(compiled)
    correct_sha = sha256_hex(compiled)
    stale_sha = "0" * len(correct_sha)
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Harness Fixture %s" % slug,
        "version": version,
        "tier": tier,
        "domain": "harness_validation",
        "oracle_kind": "python_exec",
        "token_budget": TIER_CEILINGS[tier],
        "actual_tokens_est": 999999 if stale_hashes else max(
            1, (len(compiled) + 3) // 4
        ),
        "byte0_sha256": stale_sha if stale_hashes else correct_sha,
        "layers_sha256": stale_sha if stale_hashes else correct_sha,
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    for kind in ("dev", "unseen"):
        tasks = [
            {
                "id": "%s-%s-01" % (slug, kind),
                "prompt": "Write a small helper for the %s fixture case one." % kind,
                "oracle_kind": "python_exec",
            },
            {
                "id": "%s-%s-02" % (slug, kind),
                "prompt": "Write a small helper for the %s fixture case two." % kind,
                "oracle_kind": "python_exec",
            },
        ]
        (pack / "bench" / ("%s.jsonl" % kind)).write_text(
            "".join(json.dumps(t) + "\n" for t in tasks), encoding="utf-8"
        )
    return pack, compiled


def copy_tool_mirror(tmp_root):
    """Copy the real tool into tmp_root/tools, mirroring the hermetic pattern."""
    tools_dir = pathlib.Path(tmp_root) / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(TOOL_SCRIPT, tools_dir / "incodafab.py")
    return tools_dir / "incodafab.py"


def run_validate_fix_hashes(tmp_root):
    tmp_root = pathlib.Path(tmp_root)
    tool = tmp_root / "tools" / "incodafab.py"
    return subprocess.run(
        [
            sys.executable,
            str(tool),
            "validate",
            "--root",
            str(tmp_root),
            "--fix-hashes",
            "--min-packs",
            "1",
        ],
        cwd=str(tmp_root),
        capture_output=True,
        text=True,
        timeout=60,
    )


def read_manifest(pack):
    return json.loads((pack / "manifest.json").read_text(encoding="utf-8"))


class EvalHarnessBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="evals_harness_")
        self.tmp_root = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class TestEvalHarnessDeterminism(EvalHarnessBase):
    def test_repeated_runs_byte_identical_stdout_and_receipt_modulo_ts(self):
        self.assertTrue(EVAL_SCRIPT.is_file(), "missing eval script")
        incodas_root, created = build_eval_incocas_root(self.tmp_root)
        out_path = self.tmp_root / "receipt.json"
        runs = []
        for _ in range(2):
            proc = run_eval_cli(incodas_root, out_path)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(
                proc.stdout.startswith("DESIGN_AND_RSI_EVAL_COMPLETE "),
                repr(proc.stdout),
            )
            runs.append((proc.stdout.encode("utf-8"), out_path.read_bytes()))
        # Same --out path, so stdout must be byte-identical across runs.
        self.assertEqual(runs[0][0], runs[1][0])
        # Receipts embed a wall-clock ts; everything else, compared as
        # canonical JSON bytes, must be byte-identical.
        receipts = []
        for _raw_stdout, raw_receipt in runs:
            receipt = json.loads(raw_receipt.decode("utf-8"))
            self.assertIn("ts", receipt)
            receipt.pop("ts")
            receipts.append(receipt)
        self.assertEqual(receipts[0], receipts[1])
        self.assertEqual(
            canonical_bytes(receipts[0]), canonical_bytes(receipts[1])
        )
        packs = receipts[0]["rsi_evals"]["incodafab"]["packs"]
        self.assertEqual(receipts[0]["rsi_evals"]["incodafab"]["total_packs"],
                         len(created))
        self.assertEqual([row["slug"] for row in packs], sorted(created))

    def test_sorted_discovery_independent_of_creation_order(self):
        incodas_root, created = build_eval_incocas_root(self.tmp_root)
        # Guard the probe premise: fixtures really were created reversed.
        self.assertEqual(created, sorted(created, reverse=True))
        self.assertNotEqual(created, sorted(created))
        out_path = self.tmp_root / "sorted-receipt.json"
        proc = run_eval_cli(incodas_root, out_path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        receipt = json.loads(out_path.read_text(encoding="utf-8"))
        slugs = [
            row["slug"]
            for row in receipt["rsi_evals"]["incodafab"]["packs"]
        ]
        self.assertEqual(slugs, sorted(created))
        self.assertEqual(len(slugs), len(created))

    def test_empty_root_repeated_runs_are_deterministic(self):
        empty_root = self.tmp_root / "empty-incodas"
        empty_root.mkdir(parents=True)
        out_path = self.tmp_root / "empty-receipt.json"
        stdouts = []
        for _ in range(2):
            proc = run_eval_cli(empty_root, out_path)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            stdouts.append(proc.stdout.encode("utf-8"))
            receipt = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(
                receipt["rsi_evals"]["incodafab"]["total_packs"], 0
            )
            self.assertEqual(receipt["rsi_evals"]["incodafab"]["packs"], [])
        self.assertEqual(stdouts[0], stdouts[1])


class TestEvalHarnessMissingInput(EvalHarnessBase):
    def test_missing_incodas_root_nonzero_and_no_partial_output(self):
        missing_root = self.tmp_root / "does-not-exist"
        out_path = self.tmp_root / "out" / "receipt.json"
        proc = run_eval_cli(missing_root, out_path)
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("does-not-exist", proc.stderr)
        self.assertFalse(out_path.exists(), "partial output was written")
        self.assertFalse(
            out_path.parent.exists(),
            "output parent directory was created on failure",
        )

    def test_incodas_root_is_file_nonzero_and_no_partial_output(self):
        file_root = self.tmp_root / "not-a-directory"
        file_root.write_text("plain file", encoding="utf-8")
        out_path = self.tmp_root / "out" / "receipt.json"
        proc = run_eval_cli(file_root, out_path)
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertFalse(out_path.exists(), "partial output was written")
        self.assertFalse(out_path.parent.exists())

    def test_out_is_directory_nonzero_and_directory_stays_empty(self):
        incodas_root, _created = build_eval_incocas_root(self.tmp_root)
        out_dir = self.tmp_root / "receipt-as-dir"
        out_dir.mkdir(parents=True)
        proc = run_eval_cli(incodas_root, out_dir)
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(list(out_dir.iterdir()), [])

    def test_malformed_manifest_nonzero_and_no_partial_output(self):
        pack = self.tmp_root / "incodas" / "broken-harness"
        pack.mkdir(parents=True)
        (pack / "manifest.json").write_text("{ truncated", encoding="utf-8")
        out_path = self.tmp_root / "out" / "receipt.json"
        proc = run_eval_cli(self.tmp_root / "incodas", out_path)
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("manifest", proc.stderr.lower())
        self.assertFalse(out_path.exists(), "partial output was written")
        self.assertFalse(out_path.parent.exists())


class TestIncodaFabCatalogIdempotence(EvalHarnessBase):
    def test_fix_hashes_twice_second_run_no_diff(self):
        self.assertTrue(TOOL_SCRIPT.is_file(), "missing incodafab tool")
        real_catalog_before = (
            REAL_CATALOG.read_bytes() if REAL_CATALOG.is_file() else None
        )
        copy_tool_mirror(self.tmp_root)
        slug = "harness-fake-pack"
        pack, compiled = build_fake_pack(
            self.tmp_root, slug, stale_hashes=True
        )
        correct_sha = sha256_hex(compiled)
        # Premise: the fixture really starts with stale hashes.
        self.assertNotEqual(read_manifest(pack)["byte0_sha256"], correct_sha)
        self.assertFalse((ROOT / slug / "manifest.json").exists())

        first = run_validate_fix_hashes(self.tmp_root)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("VALIDATED %d Incoda packs" % 1, first.stdout)
        manifest_after_first = read_manifest(pack)
        self.assertEqual(manifest_after_first["byte0_sha256"], correct_sha)
        self.assertEqual(manifest_after_first["layers_sha256"], correct_sha)
        self.assertEqual(
            manifest_after_first["actual_tokens_est"],
            max(1, (len(compiled) + 3) // 4),
        )
        mirror_catalog = self.tmp_root / "CATALOG.json"
        self.assertTrue(mirror_catalog.is_file(), "mirror catalog missing")
        catalog = json.loads(mirror_catalog.read_text(encoding="utf-8"))
        self.assertEqual(catalog["pack_count"], len([slug]))
        self.assertEqual(catalog["pack_count"], len(catalog["packs"]))
        self.assertEqual([e["slug"] for e in catalog["packs"]], [slug])
        snapshot_after_first = snapshot_tree(self.tmp_root, skip_tool=True)

        second = run_validate_fix_hashes(self.tmp_root)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout, first.stdout)
        snapshot_after_second = snapshot_tree(self.tmp_root, skip_tool=True)
        self.assertEqual(
            snapshot_after_second,
            snapshot_after_first,
            "second --fix-hashes run changed files: %s"
            % sorted(
                k
                for k in set(snapshot_after_first) | set(snapshot_after_second)
                if snapshot_after_first.get(k) != snapshot_after_second.get(k)
            ),
        )
        real_catalog_after = (
            REAL_CATALOG.read_bytes() if REAL_CATALOG.is_file() else None
        )
        self.assertEqual(real_catalog_after, real_catalog_before)

    def test_fix_hashes_repairs_corrupted_hash_then_is_idempotent(self):
        copy_tool_mirror(self.tmp_root)
        slug = "harness-corrupt-pack"
        pack, compiled = build_fake_pack(self.tmp_root, slug)
        correct_sha = sha256_hex(compiled)
        first = run_validate_fix_hashes(self.tmp_root)
        self.assertEqual(first.returncode, 0, first.stderr)
        snapshot_clean = snapshot_tree(self.tmp_root, skip_tool=True)

        # Corrupt the manifest hash, then prove one fix run restores it.
        manifest = read_manifest(pack)
        manifest["byte0_sha256"] = "f" * len(correct_sha)
        (pack / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        repair = run_validate_fix_hashes(self.tmp_root)
        self.assertEqual(repair.returncode, 0, repair.stderr)
        self.assertEqual(read_manifest(pack)["byte0_sha256"], correct_sha)
        self.assertEqual(
            snapshot_tree(self.tmp_root, skip_tool=True), snapshot_clean
        )

        again = run_validate_fix_hashes(self.tmp_root)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(
            snapshot_tree(self.tmp_root, skip_tool=True), snapshot_clean
        )

    def test_mirror_catalog_sorted_discovery_reverse_creation(self):
        real_catalog_before = (
            REAL_CATALOG.read_bytes() if REAL_CATALOG.is_file() else None
        )
        copy_tool_mirror(self.tmp_root)
        slugs = ["harness-zeta-pack", "harness-alpha-pack"]
        for slug in slugs:
            build_fake_pack(self.tmp_root, slug, stale_hashes=True)
        proc = run_validate_fix_hashes(self.tmp_root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        catalog = json.loads(
            (self.tmp_root / "CATALOG.json").read_text(encoding="utf-8")
        )
        self.assertEqual(catalog["pack_count"], len(slugs))
        self.assertEqual(
            [e["slug"] for e in catalog["packs"]], sorted(slugs)
        )
        real_catalog_after = (
            REAL_CATALOG.read_bytes() if REAL_CATALOG.is_file() else None
        )
        self.assertEqual(real_catalog_after, real_catalog_before)


if __name__ == "__main__":
    unittest.main()
