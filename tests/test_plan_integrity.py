"""Tests for strict anti-overfitting, plan integrity, and receipts.

Stdlib unittest only, synthetic local data, no mocks or downloads.
Exercises sidora/prepare_sidora_v2_config.py: epoch and min_steps
bounds, finite bounded hyperparameters, explicit eligible packs,
no hidden scratch path, and deterministic receipts with exact
input byte hashes.
"""

import hashlib
import importlib.util
import json
import math
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "sidora" / "prepare_sidora_v2_config.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("prepare_sidora_v2_config", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CFG = _load_module()


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_manifest():
    return {
        "counts": {"in": 10, "dropped": 0, "leaked": 2, "deduped": 1, "out": 7},
        "deduped": 1,
        "dropped": 0,
        "in": 10,
        "input_file": "teacher_corpus_v2.jsonl",
        "leaked": 2,
        "out": 7,
        "output_file": "teacher_sft.jsonl",
        "output_sha256": hashlib.sha256(b"synthetic sft bytes\n").hexdigest(),
        "seed": 42,
        "unseen_files": ["unseen.jsonl"],
    }


def make_card(manifest=None):
    manifest = make_manifest() if manifest is None else manifest
    return {
        "corpus_file": "teacher_corpus_v2.jsonl",
        "corpus_sha256": hashlib.sha256(b"synthetic canonical corpus").hexdigest(),
        "excluded_unseen_count": 2,
        "excluded_unseen_ids": ["u1", "u2"],
        "manifest": {
            "file": "teacher_sft.jsonl.stats.json",
            "output_file": "teacher_sft.jsonl",
            "present": True,
            "sha256": manifest["output_sha256"],
        },
        "per_pack": {"alpha-pack": 6, "zeta-pack": 4},
        "per_split": {"dev": 10},
        "receipt": None,
        "schema_version": "mogos.teacher-dataset-card/1",
        "teacher_incoda_slugs": ["alpha-pack", "zeta-pack"],
        "total_records": 10,
    }


def small_card(total=3):
    card = make_card()
    card["total_records"] = total
    card["per_pack"] = {"alpha-pack": total}
    card["per_split"] = {"dev": total}
    card["teacher_incoda_slugs"] = ["alpha-pack"]
    card["excluded_unseen_count"] = 0
    card["excluded_unseen_ids"] = []
    return card


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    path.write_bytes(text.encode("utf-8"))
    return path


def run_cli(args, cwd):
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = "0"
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(cwd),
        env=env,
    )


class AntiOverfittingTests(unittest.TestCase):
    def test_defaults_are_strict(self):
        config = CFG.build_config(make_card(), make_manifest())
        self.assertEqual(config["training"]["epochs"], 1)
        self.assertEqual(config["training"]["min_steps"], 0)
        self.assertEqual(CFG.DEFAULT_EPOCHS, 1)
        self.assertEqual(CFG.DEFAULT_MIN_STEPS, 0)
        self.assertEqual(CFG.MAX_EPOCHS, 3)

    def test_epoch_bounds(self):
        for ok in (1, 2, 3):
            with self.subTest(epochs=ok):
                cfg = CFG.build_config(make_card(), make_manifest(), epochs=ok)
                self.assertEqual(cfg["training"]["epochs"], ok)
        for bad in (0, 4, 12, 60, -1, True, 1.5, "1"):
            with self.subTest(epochs=repr(bad)):
                with self.assertRaises(ValueError):
                    CFG.build_config(make_card(), make_manifest(), epochs=bad)

    def test_old_12_epochs_60_steps_rejected_on_small_set(self):
        card = small_card(3)
        with self.assertRaises(ValueError):
            CFG.build_config(card, None, epochs=12)
        with self.assertRaises(ValueError):
            CFG.build_config(card, None, epochs=1, min_steps=60)
        cfg = CFG.build_config(card, None, epochs=1, min_steps=0)
        self.assertEqual(cfg["training"]["epochs"], 1)
        self.assertEqual(cfg["training"]["min_steps"], 0)

    def test_min_steps_must_be_zero(self):
        for bad in (1, 12, 60, -1, True, 0.5):
            with self.subTest(min_steps=repr(bad)):
                with self.assertRaises(ValueError):
                    CFG.build_config(make_card(), make_manifest(), min_steps=bad)

    def test_bounded_finite_hyperparameters(self):
        ok_cases = [
            {"rank": 1},
            {"rank": 64},
            {"alpha": 1},
            {"alpha": 128},
            {"learning_rate": 0.001},
            {"learning_rate": 1e-6},
            {"max_seq_len": 128},
            {"max_seq_len": 8192},
        ]
        for kwargs in ok_cases:
            with self.subTest(kwargs=kwargs):
                CFG.build_config(make_card(), make_manifest(), **kwargs)
        bad_cases = [
            {"rank": 0},
            {"rank": 65},
            {"rank": True},
            {"alpha": 0},
            {"alpha": 129},
            {"learning_rate": 0},
            {"learning_rate": -1e-4},
            {"learning_rate": 0.0011},
            {"learning_rate": 0.01},
            {"learning_rate": math.inf},
            {"learning_rate": math.nan},
            {"learning_rate": True},
            {"learning_rate": "3e-4"},
            {"max_seq_len": 0},
            {"max_seq_len": 127},
            {"max_seq_len": 8193},
            {"max_seq_len": True},
        ]
        for kwargs in bad_cases:
            with self.subTest(kwargs=repr(kwargs)):
                with self.assertRaises(ValueError):
                    CFG.build_config(make_card(), make_manifest(), **kwargs)


class EligiblePackTests(unittest.TestCase):
    def test_default_eligible_packs_are_card_slugs(self):
        config = CFG.build_config(make_card(), make_manifest())
        self.assertEqual(config["eligible_packs"], ["alpha-pack", "zeta-pack"])

    def test_explicit_exact_match_accepted(self):
        config = CFG.build_config(
            make_card(), make_manifest(), eligible_packs=["zeta-pack", "alpha-pack"]
        )
        self.assertEqual(config["eligible_packs"], ["alpha-pack", "zeta-pack"])

    def test_subset_superset_duplicate_and_empty_rejected(self):
        bad_values = [
            ["alpha-pack"],
            ["alpha-pack", "zeta-pack", "extra-pack"],
            ["alpha-pack", "alpha-pack"],
            [],
            "alpha-pack",
            ["alpha-pack", ""],
            [1, "zeta-pack"],
        ]
        for bad in bad_values:
            with self.subTest(eligible=repr(bad)):
                with self.assertRaises(ValueError):
                    CFG.build_config(make_card(), make_manifest(), eligible_packs=bad)

    def test_card_eligible_packs_must_match_exactly(self):
        card = make_card()
        card["eligible_packs"] = ["alpha-pack"]
        with self.assertRaises(ValueError):
            CFG.build_config(card, make_manifest())
        card = make_card()
        card["eligible_packs"] = ["zeta-pack", "alpha-pack"]
        config = CFG.build_config(card, make_manifest())
        self.assertEqual(config["eligible_packs"], ["alpha-pack", "zeta-pack"])
        with self.assertRaises(ValueError):
            CFG.build_config(card, make_manifest(), eligible_packs=["alpha-pack"])


class ReceiptTests(unittest.TestCase):
    def test_default_receipt_is_canonical_and_deterministic(self):
        first = CFG.build_config(make_card(), make_manifest())
        second = CFG.build_config(make_card(), make_manifest())
        self.assertEqual(CFG.render_config(first), CFG.render_config(second))
        self.assertEqual(first["receipts"]["input_byte_hash_mode"], "canonical")
        self.assertIsNone(first["receipts"]["inputs"]["dataset_card"]["byte_sha256"])
        self.assertIsNone(first["receipts"]["inputs"]["teacher_manifest"]["byte_sha256"])
        self.assertEqual(
            first["receipts"]["inputs"]["dataset_card"]["sha256"],
            first["inputs"]["dataset_card"]["sha256"],
        )
        self.assertNotIn("byte_sha256", first["inputs"]["dataset_card"])
        payload = {k: v for k, v in first.items() if k != "config_sha256"}
        self.assertEqual(first["config_sha256"], _sha_text(_canonical(payload)))

    def test_exact_byte_hashes_from_files(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            card_path = write_json(base / "card.json", make_card())
            # Non canonical raw bytes: extra spaces and CRLF must change the exact hash.
            manifest_path = base / "manifest.json"
            manifest_path.write_bytes(
                (json.dumps(make_manifest(), indent=4) + "\r\n").encode("utf-8")
            )
            card_bytes = card_path.read_bytes()
            manifest_bytes = manifest_path.read_bytes()
            proc = run_cli(
                [
                    "--dataset-card", card_path,
                    "--manifest", manifest_path,
                    "--out", base / "config.json",
                    "--exact-byte-hashes",
                ],
                base,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            config = json.loads((base / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(config["receipts"]["input_byte_hash_mode"], "exact")
            self.assertEqual(
                config["receipts"]["inputs"]["dataset_card"]["byte_sha256"],
                hashlib.sha256(card_bytes).hexdigest(),
            )
            self.assertEqual(
                config["receipts"]["inputs"]["teacher_manifest"]["byte_sha256"],
                hashlib.sha256(manifest_bytes).hexdigest(),
            )
            self.assertEqual(
                config["inputs"]["dataset_card"]["byte_sha256"],
                hashlib.sha256(card_bytes).hexdigest(),
            )
            # Exact bytes differ from canonical hashes, proving raw bytes were hashed.
            self.assertNotEqual(
                config["receipts"]["inputs"]["teacher_manifest"]["byte_sha256"],
                config["inputs"]["teacher_manifest"]["sha256"],
            )
            # Deterministic repeat.
            proc = run_cli(
                [
                    "--dataset-card", card_path,
                    "--manifest", manifest_path,
                    "--out", base / "config2.json",
                    "--exact-byte-hashes",
                ],
                base,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual((base / "config.json").read_bytes(), (base / "config2.json").read_bytes())

    def test_exact_byte_hashes_api_requires_hashes(self):
        with self.assertRaises(ValueError):
            CFG.build_config(make_card(), make_manifest(), exact_byte_hashes=True)
        config = CFG.build_config(
            make_card(),
            make_manifest(),
            exact_byte_hashes=True,
            dataset_card_sha256=hashlib.sha256(b"raw card").hexdigest(),
            teacher_manifest_sha256=hashlib.sha256(b"raw manifest").hexdigest(),
        )
        self.assertEqual(
            config["receipts"]["inputs"]["dataset_card"]["byte_sha256"],
            hashlib.sha256(b"raw card").hexdigest(),
        )
        self.assertEqual(
            config["receipts"]["inputs"]["teacher_manifest"]["byte_sha256"],
            hashlib.sha256(b"raw manifest").hexdigest(),
        )

    def test_same_content_different_raw_bytes_different_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            card_path = write_json(base / "card.json", make_card())
            manifest_a = base / "a.json"
            manifest_b = base / "b.json"
            manifest_a.write_bytes((json.dumps(make_manifest(), sort_keys=True) + "\n").encode("utf-8"))
            manifest_b.write_bytes((json.dumps(make_manifest(), sort_keys=True, indent=2) + "\n").encode("utf-8"))
            outputs = []
            for manifest_path, name in ((manifest_a, "a"), (manifest_b, "b")):
                proc = run_cli(
                    [
                        "--dataset-card", card_path,
                        "--manifest", manifest_path,
                        "--out", base / f"{name}.json",
                        "--exact-byte-hashes",
                    ],
                    base,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                outputs.append((base / f"{name}.json").read_bytes())
            self.assertNotEqual(outputs[0], outputs[1])


class CliPlanIntegrityTests(unittest.TestCase):
    def test_build_from_real_files_and_failure_cases(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            card_path = write_json(base / "card.json", make_card())
            manifest_path = write_json(base / "manifest.json", make_manifest())
            config = CFG.build_config_from_files(
                card_path, manifest_path, epochs=2, eligible_packs=["alpha-pack", "zeta-pack"]
            )
            self.assertEqual(config["training"]["epochs"], 2)
            self.assertEqual(config["training"]["min_steps"], 0)
            self.assertEqual(config["eligible_packs"], ["alpha-pack", "zeta-pack"])
            # Re-check the exact-byte receipt against the raw bytes on disk.
            exact = CFG.build_config_from_files(card_path, manifest_path, exact_byte_hashes=True)
            self.assertEqual(
                exact["receipts"]["inputs"]["dataset_card"]["byte_sha256"],
                hashlib.sha256(card_path.read_bytes()).hexdigest(),
            )
            self.assertEqual(
                exact["receipts"]["inputs"]["teacher_manifest"]["byte_sha256"],
                hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            )
            for bad_kwargs in (
                {"epochs": 12},
                {"epochs": 1, "min_steps": 60},
                {"eligible_packs": ["alpha-pack"]},
                {"exact_byte_hashes": True, "dataset_card_sha256": "zz"},
            ):
                with self.subTest(bad_kwargs=bad_kwargs):
                    with self.assertRaises(ValueError):
                        CFG.build_config_from_files(card_path, manifest_path, **bad_kwargs)
            bad_path = base / "bad.json"
            bad_path.write_text("{broken\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                CFG.build_config_from_files(bad_path, manifest_path)
            with self.assertRaises(ValueError):
                CFG.build_config_from_files(card_path, base / "missing.json")
            dup_path = base / "dup.json"
            dup_path.write_text('{"a": 1, "a": 2}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                CFG.load_json_object(dup_path)

    def test_cli_defaults_and_bounds(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            card_path = write_json(base / "card.json", make_card())
            out = base / "config.json"
            proc = run_cli(["--dataset-card", card_path, "--out", out], base)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            config = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(config["training"]["epochs"], 1)
            self.assertEqual(config["training"]["min_steps"], 0)
            for args in (["--epochs", "12"], ["--epochs", "4"], ["--min-steps", "60"], ["--learning-rate", "0.01"], ["--rank", "65"]):
                with self.subTest(args=args):
                    proc = run_cli(["--dataset-card", card_path, "--out", out] + args, base)
                    self.assertEqual(proc.returncode, 1, proc.stdout)
                    self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["training"]["epochs"], 1)

    def test_cli_eligible_pack_flags(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            card_path = write_json(base / "card.json", make_card())
            out = base / "config.json"
            proc = run_cli(
                [
                    "--dataset-card", card_path,
                    "--eligible-pack", "alpha-pack",
                    "--eligible-pack", "zeta-pack",
                    "--out", out,
                ],
                base,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            proc = run_cli(
                ["--dataset-card", card_path, "--eligible-pack", "alpha-pack", "--out", out],
                base,
            )
            self.assertEqual(proc.returncode, 1, proc.stdout)

    def test_no_hidden_scratch_or_absolute_paths_in_config(self):
        config = CFG.build_config(make_card(), make_manifest())
        text = CFG.render_config(config).decode("utf-8")
        self.assertNotIn("scratch", text.lower())
        self.assertNotIn("/tmp", text)
        self.assertNotIn(str(ROOT), text)
        self.assertNotIn(chr(0x2014), text)
        self.assertEqual(config["base_model"]["name"], "openbmb/MiniCPM5-15B-A2.5B")
        self.assertEqual(config["adapter_format"], "mogos.sidora/1")
        for value in (
            config["training"]["epochs"],
            config["training"]["min_steps"],
            config["training"]["rank"],
        ):
            self.assertIsInstance(value, int)
            self.assertNotIsInstance(value, bool)

    def test_help_advertises_new_flags(self):
        proc = run_cli(["--help"], ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--min-steps", "--epochs", "--eligible-pack", "--exact-byte-hashes"):
            self.assertIn(option, proc.stdout)


if __name__ == "__main__":
    unittest.main()
