"""Dedicated suite for the zero-trust-verifier pack.

Mirrors tests/test_upgraded_packs.py discipline for one pack and adds
wiring checks: CATALOG.json registration, incoda-router routing line,
README catalog row, and structured_spec_oracle behaviour of the bench
specs (good objects pass, mutated objects fail). Standard library only.
"""

import copy
import hashlib
import importlib.util
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SLUG = "zero-trust-verifier"
BASE = ROOT / SLUG
REQUIRED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)
EM_DASH_BYTES = chr(0x2014).encode("utf-8")
TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
ROUTING_TRIGGERS = (
    "zero-trust",
    "verify",
    "harvest",
    "land",
    "falsifier",
    "parent-swap",
    "audit",
    "review",
    "hallucinated",
    "pre-merge",
    "captain verification",
)
LAWS = (
    "Fresh-clone",
    "parent-swap",
    "Git-history",
    "Live schema",
    "Adversarial tamper",
    "Honest measurement",
    "Clean-room hygiene",
)
VERDICTS = ("ACCEPT", "REJECT_AMEND", "HOLD", "DISQUALIFIED_HALLUCINATION")


def load_oracle():
    spec = importlib.util.spec_from_file_location(
        "incodafab_ztv", ROOT / "tools" / "incodafab.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.run_oracle


def good_object(benchmark=False, candidate="c111bbb"):
    obj = {
        "schema": "zero-trust-verdict/1",
        "candidate": candidate,
        "parent": "p000aaa",
        "clone": {"parent": "p000aaa", "candidate": candidate, "merge": "clean"},
        "scope": {"deletions": [], "out_of_scope": [], "bloat": [], "blocked": False},
        "build": {
            "command": "make test (fresh clone)",
            "exit_code": 0,
            "total": 42,
            "fail": 0,
            "skip": 0,
        },
        "bug_fixes": [
            {
                "bug_id": "BUG-104",
                "test": "test_retry",
                "candidate_result": "PASS",
                "parent_result": "FAIL",
                "failure_mode": "wrong output",
                "credit": True,
            }
        ],
        "live_checks": [
            {"subject": "table orders", "probe": "live schema query", "result": "present"}
        ],
        "negative_checks": [
            {"check": "--self-test", "expected": "rejected", "observed": "rejected exit 2"}
        ],
        "benchmark": {},
        "verdict": "ACCEPT",
        "blockers": [],
        "receipts": ["make test (exit 0)"],
    }
    if benchmark:
        obj["bug_fixes"] = []
        obj["benchmark"] = {
            "subject": "parser",
            "parity": "exact byte equality",
            "host_load": "0.4",
            "workers": 1,
            "binary_bytes": 1842200,
            "peak_rss": 91200000,
            "compile_s": 12.0,
            "exec_s": 1.0,
            "min": 0.9,
            "p50": 1.0,
            "p75": 1.05,
            "p90": 1.1,
            "p95": 1.15,
            "p99": 1.2,
            "max": 1.3,
            "geomean": 1.02,
        }
    return obj


class TestZeroTrustPackStructure(unittest.TestCase):
    def test_layers_exist_nonempty_and_exactly_five(self):
        self.assertTrue(BASE.is_dir())
        present = sorted(p.name for p in (BASE / "layers").glob("*.md"))
        self.assertEqual(present, sorted(REQUIRED_LAYERS))
        for name in REQUIRED_LAYERS:
            text = (BASE / "layers" / name).read_text(encoding="utf-8")
            self.assertTrue(text.strip(), name)

    def test_incoda_contains_layers_in_order_header_footer(self):
        text = (BASE / "INCODA.md").read_text(encoding="utf-8")
        cursor = 0
        for name in REQUIRED_LAYERS:
            marker = f"<!-- LAYER: {name} -->"
            self.assertGreaterEqual(text.find(marker), 0, marker)
            layer = (BASE / "layers" / name).read_text(encoding="utf-8").strip()
            idx = text.find(layer, cursor)
            self.assertNotEqual(idx, -1, name)
            cursor = idx + len(layer)
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith(f"[INCODA-PREFIX: {SLUG} |"))
        self.assertEqual(lines[-1].strip(), "[INCODA-END]")

    def test_manifest_slug_tier_hashes_tokens(self):
        man = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(man.get("slug"), SLUG)
        self.assertEqual(man.get("tier"), "standard")
        self.assertEqual(man.get("status"), "candidate")
        self.assertEqual(man.get("oracle_kind"), "structured_spec_oracle")
        actual = hashlib.sha256((BASE / "INCODA.md").read_bytes()).hexdigest()
        self.assertEqual(man.get("byte0_sha256"), actual)
        self.assertEqual(man.get("layers_sha256"), actual)
        self.assertLessEqual(man.get("actual_tokens_est"), TIER_CEILINGS["standard"])
        self.assertLessEqual(man.get("token_budget"), TIER_CEILINGS["standard"])

    def test_seven_laws_present_across_layers(self):
        corpus = "\n".join(
            (BASE / "layers" / n).read_text(encoding="utf-8") for n in REQUIRED_LAYERS
        )
        for law in LAWS:
            with self.subTest(law=law):
                self.assertIn(law, corpus)
        for verdict in VERDICTS:
            with self.subTest(verdict=verdict):
                self.assertIn(verdict, corpus)
        for token in (
            "git -C <tmp> merge --no-edit <candidate>",
            "git diff --stat",
            "git diff --diff-filter=D",
            "--self-test",
            "_broken.om",
            "-fno-sanitize-recover=all",
            "skip == 0",
            "Peak RSS",
            "p50",
            "geomean",
            "zero-trust-verdict/1",
        ):
            with self.subTest(token=token):
                self.assertIn(token, corpus)

    def test_no_em_dash_bytes_anywhere_in_pack(self):
        checked = 0
        for path in sorted(BASE.rglob("*")):
            if path.is_file():
                checked += 1
                self.assertNotIn(EM_DASH_BYTES, path.read_bytes(), str(path))
        self.assertGreater(checked, 0)


class TestZeroTrustBench(unittest.TestCase):
    def _tasks(self, split):
        lines = (BASE / "bench" / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(l) for l in lines if l.strip()]

    def test_bench_files_parse_two_each_unique_ids(self):
        seen = set()
        for split in ("dev", "unseen"):
            tasks = self._tasks(split)
            self.assertEqual(len(tasks), 2, split)
            for t in tasks:
                self.assertTrue(t["id"].strip())
                self.assertTrue(t["prompt"].strip())
                self.assertEqual(t["oracle_kind"], "structured_spec_oracle")
                self.assertNotIn(t["id"], seen)
                seen.add(t["id"])
                self.assertEqual(
                    t["oracle_spec"]["exact_values"]["schema"], "zero-trust-verdict/1"
                )

    def test_unseen_prompts_not_leaked_into_incoda(self):
        incoda_low = (BASE / "INCODA.md").read_text(encoding="utf-8").lower()
        for t in self._tasks("unseen"):
            self.assertNotIn(t["prompt"].strip().lower()[:48], incoda_low, t["id"])

    def test_oracle_accepts_crafted_good_objects(self):
        run_oracle = load_oracle()
        for split in ("dev", "unseen"):
            for t in self._tasks(split):
                with self.subTest(task=t["id"]):
                    cand = t["oracle_spec"]["exact_values"]["candidate"]
                    obj = good_object(benchmark=t["id"] == "ztv-unseen-02", candidate=cand)
                    ok, msg = run_oracle(t, "```json\n" + json.dumps(obj) + "\n```")
                    self.assertTrue(ok, f"{t['id']}: {msg}")

    def test_oracle_accepts_each_typed_verdict_with_blockers(self):
        run_oracle = load_oracle()
        for t in self._tasks("dev") + self._tasks("unseen"):
            bench = t["id"] == "ztv-unseen-02"
            cand = t["oracle_spec"]["exact_values"]["candidate"]
            for verdict in VERDICTS:
                with self.subTest(task=t["id"], verdict=verdict):
                    obj = good_object(benchmark=bench, candidate=cand)
                    obj["verdict"] = verdict
                    if verdict != "ACCEPT":
                        obj["blockers"] = ["root cause: exact failing command (exit 1)"]
                    ok, msg = run_oracle(t, "```json\n" + json.dumps(obj) + "\n```")
                    self.assertTrue(ok, f"{t['id']} {verdict}: {msg}")

    def test_oracle_rejects_mutated_objects(self):
        run_oracle = load_oracle()
        for t in self._tasks("dev") + self._tasks("unseen"):
            bench = t["id"] == "ztv-unseen-02"
            cand = t["oracle_spec"]["exact_values"]["candidate"]
            mutations = []
            m = good_object(bench, cand); m.pop("verdict"); mutations.append(m)
            m = good_object(bench, cand); m["schema"] = "wrong/9"; mutations.append(m)
            m = good_object(bench, cand); m["candidate"] = "c999zzz"; mutations.append(m)
            m = good_object(bench, cand); m["parent"] = "p999zzz"; mutations.append(m)
            m = good_object(bench, cand); m["verdict"] = "ALMOST"; mutations.append(m)
            m = good_object(bench, cand); m["receipts"] = []; mutations.append(m)
            m = good_object(bench, cand); m["live_checks"][0].pop("result"); mutations.append(m)
            m = good_object(bench, cand); m["blockers"] = ["bad " + chr(0x2014) + " dash"]; mutations.append(m)
            for mut in mutations:
                ok, _msg = run_oracle(t, json.dumps(mut))
                self.assertFalse(ok, f"{t['id']} accepted a mutated object")


class TestZeroTrustWiring(unittest.TestCase):
    def test_catalog_registration(self):
        catalog = json.loads((ROOT / "CATALOG.json").read_text(encoding="utf-8"))
        entries = [p for p in catalog["packs"] if p.get("slug") == SLUG]
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        man = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))
        actual = hashlib.sha256((BASE / "INCODA.md").read_bytes()).hexdigest()
        self.assertEqual(entry["byte0_sha256"], actual)
        self.assertEqual(entry["byte0_sha256"], man["byte0_sha256"])
        self.assertEqual(entry["tier"], "standard")
        self.assertEqual(entry["tokens_est"], man["actual_tokens_est"])
        self.assertEqual(catalog["pack_count"], len(catalog["packs"]))

    def test_router_layer_and_compiled_incoda_route_to_pack(self):
        layer = (ROOT / "incoda-router" / "layers" / "02-skills.md").read_text(encoding="utf-8")
        compiled = (ROOT / "incoda-router" / "INCODA.md").read_text(encoding="utf-8")
        for text, label in ((layer, "layers/02-skills.md"), (compiled, "INCODA.md")):
            with self.subTest(surface=label):
                self.assertIn(SLUG, text)
                low = text.lower()
                for trigger in ROUTING_TRIGGERS:
                    self.assertIn(trigger, low, f"{label} missing trigger {trigger!r}")

    def test_readme_catalog_row_and_routing_mention(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"| `{SLUG}` |", readme)
        self.assertIn("zero-trust-verifier", readme)
        self.assertNotIn(chr(0x2014), readme)


class TestZeroTrustCliDefaults(unittest.TestCase):
    """External CLI arity/defaults regression (Audit 1 cli_arity_and_defaults).

    A pack-only mutable root (single pack copy, no _star/ overlay) must
    still yield a parseable JSON receipt from compose-star with default
    flags, and corrupt Slot-0 / unknown-slug failures must emit JSON on
    stdout instead of an empty stream (which crashed JSON parsers at
    char 0). Uses shutil.which, never a bare ``command`` binary (Audit 2).
    """

    TOOL = ROOT / "tools" / "incodafab.py"

    def run_cli(self, args, cwd=None):
        return subprocess.run(
            [sys.executable, str(self.TOOL)] + list(args),
            cwd=str(cwd or ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_compose_star_pack_only_root_defaults_json(self):
        self.assertIsNotNone(shutil.which("git") or shutil.which("python3"))
        with tempfile.TemporaryDirectory(prefix="ztv_packonly_") as td:
            root = pathlib.Path(td)
            shutil.copytree(BASE, root / SLUG)
            result = self.run_cli(
                ["compose-star", "--slug", SLUG, "--root", str(root)], cwd="/tmp"
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            meta = json.loads(result.stdout)
            self.assertEqual(meta["slug"], SLUG)
            slot0 = (ROOT / "_star" / "STAR-INCODA-PREFIX.md").read_bytes()
            self.assertEqual(
                meta["slot0_sha256"], hashlib.sha256(slot0).hexdigest()
            )
            # pack and validate defaults on the same pack-only root
            packed = self.run_cli(
                ["pack", "--slug", SLUG, "--root", str(root)], cwd="/tmp"
            )
            self.assertEqual(packed.returncode, 0, packed.stderr)
            self.assertIn("PACKED " + SLUG, packed.stdout)
            validated = self.run_cli(
                ["validate", "--root", str(root), "--min-packs", "1"], cwd="/tmp"
            )
            self.assertEqual(validated.returncode, 0, validated.stderr)
            self.assertIn("VALIDATED 1 Incoda packs", validated.stdout)

    def test_compose_star_unknown_slug_stdout_is_json_rc2(self):
        result = self.run_cli(
            ["compose-star", "--slug", "slug-that-does-not-exist", "--root", str(ROOT)]
        )
        self.assertEqual(result.returncode, 2)
        meta = json.loads(result.stdout)
        self.assertEqual(meta["error"], "unknown_slug")
        self.assertIn("unknown incoda slug", result.stderr)

    def test_compose_star_print_bytes_stdout_pure_stderr_json(self):
        result = self.run_cli(
            ["compose-star", "--slug", SLUG, "--print-bytes", "--root", str(ROOT)]
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(
            result.stdout.startswith("[STAR-HARNESS-INCODA-SLOT-0 ")
        )
        meta = json.loads(result.stderr)
        self.assertEqual(meta["slug"], SLUG)


if __name__ == "__main__":
    unittest.main()
