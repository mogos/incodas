"""Tests for sidora/train_and_eval_1v1.py (test_NAME for the named module).

Stdlib unittest only, actual pure code with synthetic data. No GPU,
no torch, no mocked training, no network. Fixtures are inline dicts
plus tiny JSONL/manifest files built in a TemporaryDirectory that is
removed afterwards; nothing outside that directory is written.
"""
import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sidora"))
import train_and_eval_1v1 as mod  # noqa: E402

SEED = 7
SLUG = "alpha-pack"
PACK_BODY = b"Follow the corpus rules.\n"
PACK_HASH = hashlib.sha256(PACK_BODY).hexdigest()
META = dict(pack_sha256=PACK_HASH, plan_sha256="b" * 64, final_loss=0.25, steps_done=2)
TRAIN = [
    {"messages": [{"role": "user", "content": "train one harbor prompt"},
                  {"role": "assistant", "content": "harbor answer"}]},
    {"messages": [{"role": "user", "content": "train two lunar prompt"},
                  {"role": "assistant", "content": "lunar answer"}]},
]
UNSEEN = [
    {"id": "u1", "prompt": "unseen velvet telescope question"},
    {"id": "u2", "prompt": "unseen amber canyon question"},
]


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _write_pack(base, slug=SLUG, status="verified", train=None, unseen=None, eligible=True):
    root = pathlib.Path(base) / "root"
    corpus = pathlib.Path(base) / "corpus"
    pack = root / slug
    pack.mkdir(parents=True, exist_ok=True)
    (pack / "INCODA.md").write_bytes(PACK_BODY)
    (pack / "manifest.json").write_text(
        json.dumps({"slug": slug, "status": status, "sidora_eligible": eligible,
                    "byte0_sha256": PACK_HASH}), encoding="utf-8")
    _write_jsonl(pack / "bench" / "unseen.jsonl", UNSEEN if unseen is None else unseen)
    _write_jsonl(corpus / (slug + ".train.jsonl"), TRAIN if train is None else train)
    return root, corpus


class BudgetTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(mod.DEFAULT_EPOCHS, 1)
        self.assertEqual(mod.DEFAULT_MIN_STEPS, 0)
        self.assertEqual(mod.MAX_EPOCHS, 3)

    def test_rejects_12_epochs_and_forced_extra(self):
        with self.assertRaises(ValueError):
            mod.validate_epochs_min_steps(12, 0, 100)
        with self.assertRaises(ValueError):
            mod.validate_epochs_min_steps(4, 0, 100)
        with self.assertRaises(ValueError):
            mod.validate_epochs_min_steps(0, 0, 100)
        with self.assertRaises(ValueError):
            mod.validate_epochs_min_steps(True, 0, 100)
        mod.validate_epochs_min_steps(3, 0, 2)
        mod.validate_epochs_min_steps(1, 0, 2)

    def test_rejects_min_steps_60_on_tiny_sets(self):
        with self.assertRaises(ValueError):
            mod.validate_epochs_min_steps(1, 60, 2)
        with self.assertRaises(ValueError):
            mod.validate_epochs_min_steps(3, 60, 2)
        mod.validate_epochs_min_steps(3, 6, 2)
        mod.validate_epochs_min_steps(1, 60, 60)
        with self.assertRaises(ValueError):
            mod.validate_epochs_min_steps(1, -1, 2)
        with self.assertRaises(ValueError):
            mod.validate_epochs_min_steps(1, True, 2)

    def test_validate_args_rejects_12_and_60(self):
        with tempfile.TemporaryDirectory() as td:
            root, corpus = _write_pack(td)
            base = argparse.Namespace(seed=SEED, rank=16, max_seq_len=4096,
                max_new_tokens=4096, lr=3e-4, model_path="openbmb/MiniCPM5-15B-A2.5B",
                slugs="all", root=str(root), corpus_dir=str(corpus),
                scoreboard_only=True, epochs=12, min_steps=0)
            with self.assertRaises(ValueError):
                mod.validate_args(base)
            base.epochs = 1
            base.min_steps = 60
            # Scalar check passes (per-pack check rejects tiny sets); args valid.
            mod.validate_args(base)
            base.epochs = True
            with self.assertRaises(ValueError):
                mod.validate_args(base)


class EligibilityAndOverlapTests(unittest.TestCase):
    def test_only_core_matching_slug_eligible(self):
        for status in ("candidate", "verified", "ceiling_needs_harder_bench"):
            manifest = {"slug": SLUG, "status": status, "sidora_eligible": True}
            self.assertEqual(mod.pack_is_eligible(manifest, SLUG), (True, "eligible"))
            for bad in (False, None, "true", 1):
                self.assertFalse(mod.pack_is_eligible({**manifest, "sidora_eligible": bad}, SLUG)[0])
        self.assertFalse(mod.pack_is_eligible({"slug": SLUG, "status": "candidate"}, SLUG)[0])
        self.assertFalse(mod.pack_is_eligible({"slug": "other", "status": "verified"}, SLUG)[0])
        self.assertFalse(mod.pack_is_eligible(None, SLUG)[0])
        self.assertFalse(mod.pack_is_eligible({}, SLUG)[0])

    def test_overlap_exact_and_normalized(self):
        self.assertEqual(mod.prompt_overlap(TRAIN, UNSEEN), [])
        bad_unseen = [{"id": "u9", "prompt": "  TRAIN one harbor  prompt "}]
        self.assertEqual(mod.prompt_overlap(TRAIN, bad_unseen), ["u9"])
        same_id = [{"id": "u1", "prompt": "train two lunar prompt"}]
        self.assertEqual(mod.prompt_overlap(TRAIN, same_id), ["u1"])

    def test_preflight_verified_disjoint_passes_and_hashes(self):
        with tempfile.TemporaryDirectory() as td:
            root, corpus = _write_pack(td)
            ok, reasons, detail = mod.preflight_pack(root, corpus, SLUG, 1, 0)
            self.assertTrue(ok, reasons)
            self.assertEqual(detail["train_rows"], 2)
            self.assertEqual(detail["unseen_tasks"], 2)
            self.assertEqual(detail["overlap_ids"], [])
            canon = json.dumps(TRAIN, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
            self.assertEqual(detail["train_sha256"], hashlib.sha256(canon).hexdigest())

    def test_preflight_rejects_ineligible_overlap_and_tiny_min_steps(self):
        with tempfile.TemporaryDirectory() as td:
            root, corpus = _write_pack(pathlib.Path(td) / "a", status="candidate", eligible=False)
            ok, reasons, _ = mod.preflight_pack(root, corpus, SLUG, 1, 0)
            self.assertFalse(ok)
            self.assertTrue(any("not eligible" in r for r in reasons))
        with tempfile.TemporaryDirectory() as td:
            leak = [{"id": "u1", "prompt": "train one harbor prompt"}]
            root, corpus = _write_pack(td, unseen=leak)
            ok, reasons, detail = mod.preflight_pack(root, corpus, SLUG, 1, 0)
            self.assertFalse(ok)
            self.assertEqual(detail["overlap_ids"], ["u1"])
        with tempfile.TemporaryDirectory() as td:
            root, corpus = _write_pack(td)
            ok, reasons, _ = mod.preflight_pack(root, corpus, SLUG, 3, 60)
            self.assertFalse(ok)
            self.assertTrue(any("min-steps" in r for r in reasons))
            ok12, reasons12, _ = mod.preflight_pack(root, corpus, SLUG, 12, 0)
            self.assertFalse(ok12)

    def test_cross_pack_normalized_and_13_word_sealed_leaks(self):
        with tempfile.TemporaryDirectory() as td:
            root, corpus = _write_pack(td)
            _write_jsonl(root / "other" / "bench" / "unseen_100.jsonl",
                         [{"prompt": "ＴＲＡＩＮ one HARBOR prompt"}])
            self.assertFalse(mod.preflight_pack(root, corpus, SLUG, 1, 0)[0])
            words = " ".join(f"w{i}" for i in range(13))
            _write_jsonl(root / "sealed_holdouts_text.jsonl", [{"text": words}])
            rows = [{"messages": [{"role": "user", "content": "fresh instruction"},
                                  {"role": "assistant", "content": "prefix " + words + " suffix"}]}]
            self.assertFalse(mod.preflight_pack(root, corpus, SLUG, 1, 0, train_rows=rows)[0])

    def test_checked_byte0_changes_only_third_arm(self):
        with tempfile.TemporaryDirectory() as td:
            root, corpus = _write_pack(td)
            pack = root / SLUG
            instructions = mod.pack_instructions(pack, json.loads((pack / "manifest.json").read_bytes()))
            messages = [mod.arm_messages(SLUG, "task", instructions if a["pack_instructions"] else "")
                        for a in mod.build_arm_plan(SLUG, SEED)]
            self.assertEqual(messages[0], messages[1])
            self.assertNotEqual(messages[1], messages[2])
            self.assertEqual(messages[0][-1], messages[2][-1])
            self.assertIn(instructions, messages[2][0]["content"])
            (pack / "INCODA.md").write_bytes(b"edited")
            self.assertFalse(mod.preflight_pack(root, corpus, SLUG, 1, 0)[0])

    def test_preflight_missing_and_empty(self):
        with tempfile.TemporaryDirectory() as td:
            root, corpus = _write_pack(td, train=[], unseen=UNSEEN)
            ok, reasons, _ = mod.preflight_pack(root, corpus, SLUG, 1, 0)
            self.assertFalse(ok)
            self.assertIn("empty train corpus", reasons)


class ArmPlanTests(unittest.TestCase):
    def test_three_isolated_arms_same_seed(self):
        plan = mod.build_arm_plan(SLUG, SEED)
        self.assertEqual([a["arm"] for a in plan], ["base", "adapted", "adapted_pack"])
        self.assertEqual([a["seed"] for a in plan], [SEED, SEED, SEED])
        self.assertEqual([a["slug"] for a in plan], [SLUG, SLUG, SLUG])
        self.assertEqual([(a["adapter"], a["pack_instructions"]) for a in plan],
                         [(False, False), (True, False), (True, True)])
        with self.assertRaises(ValueError):
            mod.build_arm_plan(SLUG, True)
        with self.assertRaises(ValueError):
            mod.build_arm_plan(SLUG, "7")

    def test_receipt_three_arms_sha256_and_no_runtime_noise(self):
        details = lambda p: [{"id": "u1", "passed": True, "response": "ok"}] if p else [{"id": "u1", "passed": False, "response": "no"}]
        arm_results = {
            "base": {"passed": 0, "details": details(False)},
            "adapted": {"passed": 1, "details": details(True)},
            "adapted_pack": {"passed": 1, "details": details(True)},
        }
        rec = mod.make_receipt(slug=SLUG, base_model="cpm5-15",
            model_path="openbmb/MiniCPM5-15B-A2.5B", decomposition="dora",
            rank=16, seed=SEED, epochs=1, min_steps=0, lr=3e-4,
            train_rows=TRAIN, unseen_tasks=[UNSEEN[0]], arm_results=arm_results, **META)
        self.assertEqual(rec["base_pass"], "0/1")
        self.assertEqual(rec["sidora_pass"], "1/1")
        self.assertEqual(rec["adapted_pass"], "1/1")
        self.assertEqual(rec["adapted_pack_pass"], "1/1")
        self.assertEqual(rec["epochs"], 1)
        self.assertEqual(rec["min_steps"], 0)
        self.assertEqual(len(rec["receipt_sha256"]), 64)
        payload = {k: v for k, v in rec.items() if k != "receipt_sha256"}
        expect = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(rec["receipt_sha256"], expect)
        for noise in ("ts", "generated_at", "train_s", "eval_s", "rescored_local_at"):
            self.assertNotIn(noise, rec)
        blob = json.dumps(rec, sort_keys=True)
        self.assertNotIn(str(ROOT), blob)

    def test_replay_checks_all_three_arms_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as td:
            task = {**UNSEEN[0], "oracle_kind": "repo_tree_hygiene", "oracle_spec": {"min_paths": 1}}
            root, _ = _write_pack(td, unseen=[task])
            path = root / "sidora" / "adapters" / SLUG / "cpm5-15" / "EVAL-1V1-unseen.json"
            results = {name: {"passed": 0, "details": [
                {"id": "u1", "passed": False, "response": "[]" if name == "base" else '["README.md"]'}]}
                for name in mod.ARM_NAMES}
            args = dict(slug=SLUG, base_model="cpm5-15", model_path="local", decomposition="dora",
                        rank=16, seed=SEED, epochs=1, min_steps=0, lr=3e-4, train_rows=TRAIN,
                        unseen_tasks=[task], arm_results=results, **META)
            mod._write_json_sorted(path, mod.make_receipt(**args))
            rev = mod.rescore_saved_receipts(root)
            self.assertEqual(rev, 1)
            rec, _ = mod.checked_receipt(root, path, META["plan_sha256"])
            self.assertEqual(rec["arms"]["adapted_pack"]["pass"], "1/1")
            self.assertEqual(rec["sidora_details"], rec["adapted_details"])
            self.assertEqual(rec["adapted_pack_lift_pp"], 100)
            self.assertEqual(mod.rescore_saved_receipts(root), 0)
            with self.assertRaises(ValueError):
                mod.checked_receipt(root, path, "c" * 64)
            rec["steps_done"] = 99
            mod._write_json_sorted(path, rec)
            with self.assertRaises(ValueError):
                mod.load_ember_baseline_matrix(root)
            results["adapted_pack"]["details"][0]["id"] = "different"
            with self.assertRaises(ValueError):
                mod.make_receipt(**args)
            del results["adapted_pack"]
            with self.assertRaises(ValueError):
                mod.make_receipt(**args)

    def test_rows_sha256_deterministic(self):
        self.assertEqual(mod.rows_sha256(TRAIN), mod.rows_sha256([dict(r) for r in TRAIN]))
        self.assertNotEqual(mod.rows_sha256(TRAIN), mod.rows_sha256(UNSEEN))


class ModelFamilyAndScoreboardTests(unittest.TestCase):
    def test_both_model_families_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            root, corpus = _write_pack(td)
            for bm, mp in (("cpm5-15", "openbmb/MiniCPM5-15B-A2.5B"),
                           ("ink2mini", "thinkingmachines/Inkling-2-Mini")):
                ns = argparse.Namespace(seed=SEED, rank=16, max_seq_len=4096,
                    max_new_tokens=4096, lr=3e-4, model_path=mp, slugs="all",
                    root=str(root), corpus_dir=str(corpus), scoreboard_only=True,
                    epochs=1, min_steps=0, base_model=bm)
                mod.validate_args(ns)
                rec = mod.make_receipt(slug=SLUG, base_model=bm, model_path=mp,
                    decomposition="dora", rank=16, seed=SEED, epochs=1, min_steps=0,
                    lr=3e-4, train_rows=TRAIN, unseen_tasks=UNSEEN,
                    arm_results={n: {"passed": 0, "details": [
                        {"id": t["id"], "passed": False, "response": "no"} for t in UNSEEN]}
                        for n in mod.ARM_NAMES}, **META)
                self.assertEqual(rec["base_model"], bm)
                self.assertEqual(rec["model_path"], mp)

    def test_scoreboard_atomic_reproducible_no_timestamp(self):
        with tempfile.TemporaryDirectory() as td:
            root, corpus = _write_pack(td)
            rows1 = mod.load_ember_baseline_matrix(root)
            out1 = {"schema": "s", "seed": SEED, "epochs": 1, "min_steps": 0,
                    "total_packs": len(rows1), "matrix": rows1}
            out1["scoreboard_sha256"] = hashlib.sha256(json.dumps(out1, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
            p = root / "sidora" / "SCOREBOARD-1V1.json"
            mod._write_json_sorted(p, out1)
            first = p.read_bytes()
            mod._write_json_sorted(p, out1)
            self.assertEqual(p.read_bytes(), first)
            self.assertNotIn(b"generated_at", first)
            self.assertNotIn(str(root).encode(), first)
            self.assertFalse((root / "sidora" / "SCOREBOARD-1V1.json.tmp").exists())


class CliRealDataTests(unittest.TestCase):
    """Exercise the actual CLI/file code paths on real local data."""

    SCRIPT = ROOT / "sidora" / "train_and_eval_1v1.py"

    def _run(self, args, cwd):
        return subprocess.run([sys.executable, str(self.SCRIPT), *args],
                              capture_output=True, text=True, timeout=60, cwd=str(cwd))

    def test_help_lists_legacy_flags_and_both_models(self):
        proc = self._run(["--help"], ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for token in ("--root", "--corpus-dir", "--base-model", "ink2mini",
                      "cpm5-15", "--model-path", "--slugs", "--epochs",
                      "--min-steps", "--scoreboard-only", "--seed"):
            self.assertIn(token, proc.stdout)

    def test_epochs_12_rejected_before_any_output(self):
        with tempfile.TemporaryDirectory() as td:
            root, _corpus = _write_pack(td)
            before = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
            proc = self._run(["--root", str(root), "--epochs", "12", "--scoreboard-only"], td)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("--epochs", proc.stderr)
            self.assertFalse((root / "sidora" / "SCOREBOARD-1V1.json").exists())
            after = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
            self.assertEqual(before, after)

    def test_scoreboard_only_on_real_jsonl_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            root, corpus = _write_pack(td)
            receipt = {"task_count": 2, "baseline": {"passed": 1, "total": 2},
                       "adapted": {"passed": 2, "total": 2}, "lift_pp": 50.0}
            (root / SLUG / "EVAL-RECEIPT-unseen.json").write_text(json.dumps(receipt), encoding="utf-8")
            proc = self._run(["--root", str(root), "--corpus-dir", str(corpus), "--seed", str(SEED),
                              "--epochs", "1", "--min-steps", "0", "--scoreboard-only"], td)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            sb_path = root / "sidora" / "SCOREBOARD-1V1.json"
            self.assertTrue(sb_path.is_file())
            raw1 = sb_path.read_bytes()
            body = json.loads(raw1.decode("utf-8"))
            self.assertNotIn("generated_at", body)
            self.assertEqual(body["epochs"], 1)
            self.assertEqual(body["min_steps"], 0)
            self.assertEqual(body["seed"], SEED)
            self.assertEqual(len(body["scoreboard_sha256"]), 64)
            payload = {k: v for k, v in body.items() if k != "scoreboard_sha256"}
            expect = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
            self.assertEqual(body["scoreboard_sha256"], expect)
            self.assertNotIn(str(root).encode(), raw1)
            self.assertEqual(body["matrix"][0]["slug"], SLUG)
            proc2 = self._run(["--root", str(root), "--corpus-dir", str(corpus), "--seed", str(SEED),
                               "--epochs", "1", "--min-steps", "0", "--scoreboard-only"], td)
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertEqual(sb_path.read_bytes(), raw1)

    def test_load_jsonl_rows_real_file_and_failures(self):
        with tempfile.TemporaryDirectory() as td:
            good = pathlib.Path(td) / "rows.jsonl"
            _write_jsonl(good, TRAIN)
            self.assertEqual(mod.load_jsonl_rows(good), TRAIN)
            bad = pathlib.Path(td) / "bad.jsonl"
            bad.write_text('{"ok": 1}\nnot-json\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                mod.load_jsonl_rows(bad)
            nonobj = pathlib.Path(td) / "list.jsonl"
            nonobj.write_text('[1, 2]\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                mod.load_jsonl_rows(nonobj)
            with self.assertRaises(ValueError):
                mod.load_jsonl_rows(pathlib.Path(td) / "missing.jsonl")

    def test_file_sha256_matches_hashlib_on_real_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "data.bin"
            p.write_bytes(b"sidora-bytes\x00\x01")
            self.assertEqual(mod.file_sha256(p), hashlib.sha256(b"sidora-bytes\x00\x01").hexdigest())

    def test_resolve_slugs_all_and_explicit_on_real_tree(self):
        with tempfile.TemporaryDirectory() as td:
            _write_pack(td, slug="zeta-pack")
            root, _corpus = _write_pack(td, slug="alpha-pack")
            self.assertEqual(mod.resolve_slugs(root, "all"), ["alpha-pack", "zeta-pack"])
            self.assertEqual(mod.resolve_slugs(root, "zeta-pack,alpha-pack,zeta-pack"),
                             ["zeta-pack", "alpha-pack"])
            with self.assertRaises(ValueError):
                mod.resolve_slugs(root, "   ")


if __name__ == "__main__":
    unittest.main()
