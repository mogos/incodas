"""Tests for sidora/prepare_sidora_v2_config.py.

Stdlib unittest only. Every fixture lives under a hermetic
TemporaryDirectory; the real repository card or manifest is never read
as input or overwritten. Covered contracts:

* determinism: byte-identical configs across repeat runs, reversed
  JSON key order in the input files, different temporary directories,
  and different PYTHONHASHSEED values;
* independent hash recomputation: the config hash and the input
  hashes are recomputed in this test with plain hashlib/json calls,
  not via the module under test;
* tamper rejection: tampered card counts, tampered manifest counts,
  malformed hashes, and card/manifest descriptor mismatches all fail
  closed with no output written (pre-existing output preserved);
* missing, malformed, and duplicate-key inputs fail closed;
* no absolute paths: configs carry basenames only;
* seed handling: explicit seed wins, manifest seed next, fixed
  default 42 last; boolean and string seeds are rejected;
* split accounting: ratios sum to 1 and counts sum to total_records.
"""

import copy
import hashlib
import importlib.util
import json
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


def normalized_card(card):
    card = copy.deepcopy(card)
    card["teacher_incoda_slugs"] = sorted(card["teacher_incoda_slugs"])
    card["excluded_unseen_ids"] = sorted(card["excluded_unseen_ids"])
    return card


def normalized_manifest(manifest):
    manifest = copy.deepcopy(manifest)
    manifest["counts"] = {key: manifest["counts"][key] for key in sorted(manifest["counts"])}
    if "unseen_files" in manifest:
        manifest["unseen_files"] = sorted(manifest["unseen_files"])
    return manifest


def write_json(path, obj, reverse_keys=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if reverse_keys and isinstance(obj, dict):
        items = list(obj.items())
        items.reverse()
        text = json.dumps(dict(items), ensure_ascii=False)
    else:
        text = json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2)
    path.write_text(text + "\n", encoding="utf-8")
    return path


def run_cli(args, cwd, hashseed="0"):
    env = dict(os.environ)
    env.pop("SOURCE_DATE_EPOCH", None)
    env["PYTHONHASHSEED"] = str(hashseed)
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(cwd),
        env=env,
    )


class ConfigBuildTests(unittest.TestCase):
    def test_config_contents_and_split_accounting(self):
        config = CFG.build_config(make_card(), make_manifest())
        self.assertEqual(config["schema_version"], "mogos.sidora-v2-training-config/1")
        self.assertEqual(config["adapter_format"], "mogos.sidora/1")
        self.assertEqual(config["total_records"], 10)
        self.assertEqual(config["per_pack"], {"alpha-pack": 6, "zeta-pack": 4})
        self.assertEqual(config["per_split"], {"dev": 10})
        self.assertEqual(config["teacher_incoda_slugs"], ["alpha-pack", "zeta-pack"])
        self.assertEqual(config["corpus"]["file"], "teacher_corpus_v2.jsonl")
        self.assertEqual(config["seed"], 42)
        self.assertEqual(config["split"]["ratios"], {"train": 0.9, "validation": 0.1})
        self.assertEqual(config["split"]["counts"], {"train": 9, "validation": 1})
        self.assertEqual(sum(config["split"]["counts"].values()), config["total_records"])
        self.assertEqual(config["leakage"]["excluded_unseen_ids"], ["u1", "u2"])
        self.assertEqual(config["leakage"]["excluded_unseen_count"], 2)
        self.assertEqual(config["leakage"]["jaccard_threshold"], 0.70)
        self.assertEqual(config["training"]["rank"], 16)
        self.assertEqual(config["training"]["alpha"], 32)
        self.assertEqual(
            config["training"]["target_modules"],
            ["k_proj", "o_proj", "q_proj", "v_proj"],
        )
        self.assertEqual(len(config["config_sha256"]), 64)

    def test_config_hash_recomputed_independently(self):
        config = CFG.build_config(make_card(), make_manifest())
        payload = {key: value for key, value in config.items() if key != "config_sha256"}
        expected = _sha_text(_canonical(payload))
        self.assertEqual(config["config_sha256"], expected)
        self.assertEqual(
            config["inputs"]["dataset_card"]["sha256"],
            _sha_text(_canonical(normalized_card(make_card()))),
        )
        self.assertEqual(
            config["inputs"]["teacher_manifest"]["sha256"],
            _sha_text(_canonical(normalized_manifest(make_manifest()))),
        )
        self.assertEqual(
            config["inputs"]["combined_sha256"],
            _sha_text(
                _canonical(
                    {
                        "dataset_card": normalized_card(make_card()),
                        "teacher_manifest": normalized_manifest(make_manifest()),
                    }
                )
            ),
        )

    def test_byte_identical_on_repeated_runs(self):
        first = CFG.render_config(CFG.build_config(make_card(), make_manifest()))
        second = CFG.render_config(CFG.build_config(make_card(), make_manifest()))
        self.assertEqual(first, second)
        self.assertTrue(first.endswith(b"\n"))
        self.assertNotIn(b"\r", first)
        self.assertNotIn("\u2014".encode("utf-8"), first)

    def test_seed_precedence_and_validation(self):
        self.assertEqual(CFG.build_config(make_card(), make_manifest(), seed=7)["seed"], 7)
        self.assertEqual(CFG.build_config(make_card(), make_manifest())["seed"], 42)
        manifest_no_seed = make_manifest()
        manifest_no_seed["seed"] = 123
        self.assertEqual(CFG.build_config(make_card(), manifest_no_seed)["seed"], 123)
        del manifest_no_seed["seed"]
        card = make_card(manifest_no_seed)
        self.assertEqual(CFG.build_config(card, manifest_no_seed)["seed"], 42)
        self.assertEqual(CFG.build_config(card, None)["seed"], 42)
        for bad_seed in (True, False, "42", 4.2):
            with self.subTest(seed=repr(bad_seed)):
                with self.assertRaises(ValueError):
                    CFG.build_config(make_card(), make_manifest(), seed=bad_seed)

    def test_manifest_optional_but_validated_when_present(self):
        config = CFG.build_config(make_card(), None)
        self.assertIsNone(config["inputs"]["teacher_manifest"])
        self.assertEqual(
            config["inputs"]["combined_sha256"],
            _sha_text(_canonical({"dataset_card": normalized_card(make_card()), "teacher_manifest": None})),
        )
        with self.assertRaises(ValueError):
            CFG.build_config(make_card(), {"counts": {"in": 1}})


class TamperRejectionTests(unittest.TestCase):
    def test_tampered_card_counts_rejected(self):
        mutations = []

        card = make_card()
        card["total_records"] = 11
        mutations.append(("total_records", card))

        card = make_card()
        card["per_pack"] = {"alpha-pack": 7, "zeta-pack": 4}
        mutations.append(("per_pack_sum", card))

        card = make_card()
        card["per_split"] = {"dev": 9}
        mutations.append(("per_split_sum", card))

        card = make_card()
        card["excluded_unseen_count"] = 5
        mutations.append(("excluded_count", card))

        card = make_card()
        card["teacher_incoda_slugs"] = ["alpha-pack"]
        mutations.append(("slug_pack_mismatch", card))

        card = make_card()
        card["excluded_unseen_ids"] = ["u1", "u1"]
        mutations.append(("duplicate_excluded", card))

        card = make_card()
        card["teacher_incoda_slugs"] = ["alpha-pack", "alpha-pack", "zeta-pack"]
        mutations.append(("duplicate_slug", card))

        card = make_card()
        card["corpus_sha256"] = "Z" * 64
        mutations.append(("malformed_corpus_sha256", card))

        card = make_card()
        card["corpus_sha256"] = "abcd"
        mutations.append(("short_corpus_sha256", card))

        card = make_card()
        del card["per_pack"]
        mutations.append(("missing_per_pack", card))

        card = make_card()
        card["schema_version"] = "mogos.teacher-dataset-card/2"
        mutations.append(("wrong_schema", card))

        for name, mutated in mutations:
            with self.subTest(mutation=name):
                with self.assertRaises(ValueError):
                    CFG.build_config(mutated, make_manifest())

    def test_tampered_manifest_counts_and_hashes_rejected(self):
        mutations = []

        manifest = make_manifest()
        manifest["counts"]["out"] = 8
        mutations.append(("counts_arithmetic", manifest))

        manifest = make_manifest()
        manifest["counts"]["out"] = 6
        manifest["out"] = 7
        mutations.append(("top_level_mirror", manifest))

        manifest = make_manifest()
        manifest["counts"] = {"in": 9, "dropped": 0, "leaked": 1, "deduped": 1, "out": 7}
        manifest["in"] = 9
        manifest["leaked"] = 1
        mutations.append(("manifest_in_vs_card_total", manifest))

        manifest = make_manifest()
        manifest["output_sha256"] = "not-a-hash"
        mutations.append(("malformed_output_sha256", manifest))

        manifest = make_manifest()
        manifest["output_sha256"] = hashlib.sha256(b"other bytes").hexdigest()
        mutations.append(("descriptor_sha_mismatch", manifest))

        manifest = make_manifest()
        manifest["output_file"] = "other_sft.jsonl"
        mutations.append(("descriptor_output_file_mismatch", manifest))

        manifest = make_manifest()
        manifest["unseen_files"] = ["unseen.jsonl", "unseen.jsonl"]
        mutations.append(("duplicate_unseen_files", manifest))

        manifest = make_manifest()
        manifest["seed"] = True
        mutations.append(("boolean_manifest_seed", manifest))

        manifest = make_manifest()
        manifest["counts"]["out"] = True
        mutations.append(("boolean_count", manifest))

        for name, mutated in mutations:
            with self.subTest(mutation=name):
                card = make_card()
                # Keep the card descriptor in step with the manifest copy
                # for the two mutations that are not descriptor checks.
                if name not in ("descriptor_sha_mismatch", "descriptor_output_file_mismatch"):
                    if isinstance(mutated.get("output_sha256"), str) and len(mutated["output_sha256"]) == 64:
                        card["manifest"]["sha256"] = mutated["output_sha256"]
                with self.assertRaises(ValueError):
                    CFG.build_config(card, mutated)

    def test_invalid_scalars_and_paths_rejected(self):
        with self.assertRaises(ValueError):
            CFG.build_config(make_card(), make_manifest(), rank=True)
        with self.assertRaises(ValueError):
            CFG.build_config(make_card(), make_manifest(), rank=0)
        with self.assertRaises(ValueError):
            CFG.build_config(make_card(), make_manifest(), alpha=-1)
        with self.assertRaises(ValueError):
            CFG.build_config(make_card(), make_manifest(), train_ratio=0.8, validation_ratio=0.1)
        with self.assertRaises(ValueError):
            CFG.build_config(make_card(), make_manifest(), train_ratio=1.0, validation_ratio=0.0)
        with self.assertRaises(ValueError):
            CFG.build_config(make_card(), make_manifest(), base_model="/abs/local/model")
        card = make_card()
        card["corpus_file"] = "/tmp/teacher_corpus_v2.jsonl"
        with self.assertRaises(ValueError):
            CFG.build_config(card, make_manifest())
        manifest = make_manifest()
        manifest["input_file"] = "/tmp/teacher_corpus_v2.jsonl"
        with self.assertRaises(ValueError):
            CFG.build_config(make_card(), manifest)


class FileInputTests(unittest.TestCase):
    def test_missing_malformed_and_duplicate_key_files_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            with self.assertRaises(ValueError):
                CFG.load_json_object(base / "missing.json")

            bad = base / "bad.json"
            bad.write_text("{not json\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "malformed JSON"):
                CFG.load_json_object(bad)

            dup = base / "dup.json"
            dup.write_text('{"a": 1, "a": 2}\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                CFG.load_json_object(dup)

            not_object = base / "list.json"
            not_object.write_text("[1, 2]\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "JSON object"):
                CFG.load_json_object(not_object)

    def test_cli_byte_identical_across_dirs_key_order_and_hashseed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            outputs = []
            for label, reverse, hashseed in (("a", False, "0"), ("b", True, "98765")):
                work = base / label / "deep"
                card = make_card()
                manifest = make_manifest()
                card_path = write_json(
                    work / "inputs" / "teacher_dataset_card.json", card, reverse_keys=reverse
                )
                manifest_path = write_json(
                    work / "inputs" / "teacher_sft.jsonl.stats.json", manifest, reverse_keys=reverse
                )
                out = work / "sidora_v2_training_config.json"
                proc = run_cli(
                    ["--dataset-card", card_path, "--manifest", manifest_path, "--out", out],
                    work,
                    hashseed=hashseed,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertTrue(proc.stdout.startswith("SIDORA_V2_CONFIG_READY "), proc.stdout)
                data = out.read_bytes()
                text = data.decode("utf-8")
                self.assertNotIn(str(base), text)
                self.assertNotIn(str(work), text)
                parsed = json.loads(text)
                self.assertNotIn("/", parsed["corpus"]["file"])
                self.assertNotIn("\\", parsed["corpus"]["file"])
                outputs.append(data)
                # A repeat run over the same inputs is byte-stable too.
                proc2 = run_cli(
                    ["--dataset-card", card_path, "--manifest", manifest_path, "--out", out],
                    work,
                    hashseed="1",
                )
                self.assertEqual(proc2.returncode, 0, proc2.stderr)
                self.assertEqual(out.read_bytes(), data)
            self.assertEqual(outputs[0], outputs[1])

    def test_cli_check_round_trip_and_tamper_preserves_output(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            card_path = write_json(base / "card.json", make_card())
            manifest_path = write_json(base / "manifest.json", make_manifest())
            out = base / "config.json"
            proc = run_cli(
                ["--dataset-card", card_path, "--manifest", manifest_path, "--out", out], base
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            original = out.read_bytes()

            proc = run_cli(
                ["--dataset-card", card_path, "--manifest", manifest_path, "--out", out, "--check"],
                base,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(proc.stdout.startswith("SIDORA_V2_CONFIG_CHECK_OK "), proc.stdout)
            self.assertEqual(out.read_bytes(), original)

            tampered = make_card()
            tampered["total_records"] = 99
            write_json(card_path, tampered)
            proc = run_cli(
                ["--dataset-card", card_path, "--manifest", manifest_path, "--out", out], base
            )
            self.assertEqual(proc.returncode, 1, proc.stdout)
            self.assertIn("error:", proc.stderr)
            self.assertEqual(out.read_bytes(), original)

            proc = run_cli(
                [
                    "--dataset-card", card_path,
                    "--manifest", base / "does-not-exist.json",
                    "--out", out,
                ],
                base,
            )
            self.assertEqual(proc.returncode, 1, proc.stdout)
            self.assertEqual(out.read_bytes(), original)

    def test_cli_help_lists_options(self):
        proc = run_cli(["--help"], ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--dataset-card", "--manifest", "--out", "--seed", "--check"):
            self.assertIn(option, proc.stdout)


if __name__ == "__main__":
    unittest.main()
