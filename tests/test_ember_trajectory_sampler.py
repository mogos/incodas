"""Tests for sidora/ember_trajectory_sampler.py.

Hermetic temp fixture packs only. Covers seed determinism, stable
sorted JSONL bytes, dedup by trajectory id, leakage exclusion (exact
unseen id, unseen hash, normalized prompt hash, trigram Jaccard, and
assistant containment), and oracle rejection (missing manifest,
invalid manifest, missing bench evidence, missing or failed receipt,
empty layer) with oracle_verified false on every rejected candidate.
"""

import hashlib
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "sidora" / "ember_trajectory_sampler.py"
BUILDER = ROOT / "sidora" / "build_teacher_corpus_v2.py"

spec = importlib.util.spec_from_file_location("ember_trajectory_sampler", SCRIPT)
sampler = importlib.util.module_from_spec(spec)
sys.modules["ember_trajectory_sampler"] = sampler
spec.loader.exec_module(sampler)

V2_FIELDS = set(sampler.TRAJECTORY_FIELDS)

LAYER_BODY = "# Invariant: return only the artifact\n\nKeep outputs minimal and exact.\n"
UNSEEN_PROMPT = "Quantum lanterns orbit violet harbor surveillance engines."


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _norm(text):
    return re.sub(r"\s+", " ", text.strip().casefold())


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")


def _make_pack(base, slug="alpha-pack", *, dev=None, unseen=None, receipt=None,
               layers=None, manifest="slug", slug_override=None):
    pack = pathlib.Path(base) / slug
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    if manifest == "slug":
        (pack / "manifest.json").write_text(
            json.dumps({"slug": slug_override or slug}), encoding="utf-8")
    elif manifest == "raw":
        (pack / "manifest.json").write_text("{not json", encoding="utf-8")
    elif manifest == "missing":
        pass
    elif manifest == "empty_slug":
        (pack / "manifest.json").write_text(json.dumps({"slug": ""}), encoding="utf-8")
    if dev is not None:
        _write_jsonl(pack / "bench" / "dev.jsonl", dev)
    if unseen is not None:
        _write_jsonl(pack / "bench" / "unseen.jsonl", unseen)
    if receipt is not None:
        (pack / "EVAL-RECEIPT-dev.json").write_text(json.dumps(receipt), encoding="utf-8")
    layer_map = {"00-invariants": LAYER_BODY} if layers is None else layers
    for stem, body in layer_map.items():
        p = pack / "layers" / (stem + ".md")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    return pack


def _dev(rid="d1", prompt="Explain semaphore queues for harbor cranes briefly."):
    return {"id": rid, "prompt": prompt, "oracle_kind": "exact",
            "oracle_spec": {"expected": "3"}}


def _receipt(*ids, passed=True):
    return {"adapted": {"results": [
        {"id": i, "passed": passed, "detail": "ok", "infra_error": False} for i in ids
    ]}}


def _rejections(result):
    return {r["trajectory_id"]: r for r in result.rejected}


def _valid_record(tid="alpha-pack__dev__d1", record_id="d1",
                  prompt="Explain semaphore queues for harbor cranes briefly.",
                  assistant="Oracle kind: exact. Oracle verdict: passed (score 1.0, detail: passed)."):
    core = {
        "id": tid,
        "trajectory_id": tid,
        "pack": "alpha-pack",
        "pack_slug": "alpha-pack",
        "split": "dev",
        "kind": "dev_task",
        "record_id": record_id,
        "prompt": prompt,
        "messages": [
            {"role": "system", "content": sampler.TEACHER_SYSTEM_TEMPLATE.format(slug="alpha-pack")},
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": assistant},
        ],
        "oracle_kind": "exact",
        "oracle_outcome": "passed",
        "oracle_verdict": "passed",
        "oracle_score": 1.0,
        "oracle_detail": "passed",
        "source_hash": _sha(prompt),
        "pack_context_hash": _sha("ctx"),
    }
    rec = dict(core)
    rec["trajectory_hash"] = sampler.compute_trajectory_hash(core)
    return rec


def _reseal(rec):
    rec = dict(rec)
    rec["trajectory_hash"] = sampler.compute_trajectory_hash(
        {k: v for k, v in rec.items() if k != "trajectory_hash"})
    return rec


class EmberSamplerDeterminismTests(unittest.TestCase):
    def test_schema_fields_exact_and_hash_recomputes(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(td, dev=[_dev()], unseen=[{"id": "u1", "prompt": UNSEEN_PROMPT}],
                              receipt=_receipt("d1"))
            result = sampler.sample_from_packs([pack])
            self.assertEqual(len(result.records), 2)
            for rec in result.records:
                self.assertEqual(set(rec.keys()), V2_FIELDS)
                core = {k: v for k, v in rec.items() if k != "trajectory_hash"}
                self.assertEqual(sampler.compute_trajectory_hash(core), rec["trajectory_hash"])
                self.assertEqual(rec["id"], rec["trajectory_id"])
                self.assertEqual(rec["split"], "dev")
                self.assertEqual([m["role"] for m in rec["messages"]],
                                 ["system", "user", "assistant"])
                self.assertEqual(rec["messages"][1]["content"], rec["prompt"])
            self.assertEqual(result.stats["oracle_rejected"], 0)

    def test_sorted_ids_and_canonical_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            devs = [_dev("d2", "Describe lunar greenhouse irrigation cycles clearly."),
                    _dev("d1")]
            pack = _make_pack(
                td, dev=devs,
                unseen=[{"id": "u1", "prompt": UNSEEN_PROMPT}],
                receipt=_receipt("d1", "d2"),
                layers={"00-invariants": LAYER_BODY, "01-extra": "# Extra\n\nBe exact.\n"})
            result = sampler.sample_from_packs([pack])
            ids = [r["trajectory_id"] for r in result.records]
            self.assertEqual(ids, sorted(ids))
            data = sampler.render_jsonl(result.records)
            self.assertTrue(data.endswith(b"\n"))
            self.assertNotIn(b"\r", data)
            for line in data.decode("utf-8").splitlines():
                self.assertEqual(line, _canonical(json.loads(line)))

    def test_seed_repeat_and_limit_determinism(self):
        with tempfile.TemporaryDirectory() as td:
            devs = [_dev("d%d" % i, "Explain semaphore queues number %d for harbor cranes briefly." % i)
                    for i in range(6)]
            pack = _make_pack(td, dev=devs,
                              unseen=[{"id": "u1", "prompt": UNSEEN_PROMPT}],
                              receipt=_receipt(*[r["id"] for r in devs]), layers={})
            full1 = sampler.sample_from_packs([pack], seed=7)
            full2 = sampler.sample_from_packs([pack], seed=7)
            self.assertEqual(sampler.render_jsonl(full1.records),
                             sampler.render_jsonl(full2.records))
            lim1 = sampler.sample_from_packs([pack], seed=11, limit=2)
            lim2 = sampler.sample_from_packs([pack], seed=11, limit=2)
            self.assertEqual(len(lim1.records), 2)
            self.assertEqual(sampler.render_jsonl(lim1.records),
                             sampler.render_jsonl(lim2.records))
            self.assertEqual(lim1.stats["not_sampled"], len(full1.records) - 2)
            zero = sampler.sample_from_packs([pack], seed=11, limit=0)
            self.assertEqual(zero.records, [])
            self.assertEqual(zero.stats["not_sampled"], len(full1.records))

    def test_limit_larger_than_pool_and_invalid_seed_limit(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(td, dev=[_dev()], unseen=[], receipt=_receipt("d1"))
            big = sampler.sample_from_packs([pack], seed=3, limit=999)
            self.assertEqual(len(big.records), 2)
            with self.assertRaises(ValueError):
                sampler.sample_from_packs([pack], seed=True)
            with self.assertRaises(ValueError):
                sampler.sample_from_packs([pack], seed="7")
            with self.assertRaises(ValueError):
                sampler.sample_from_packs([pack], limit=-1)
            with self.assertRaises(ValueError):
                sampler.sample_candidate_records([], limit=1.5)

    def test_builder_parity_for_good_pack(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            pack = _make_pack(base / "root", dev=[_dev()], unseen=[{"id": "u9", "prompt": UNSEEN_PROMPT}],
                              receipt=_receipt("d1"))
            root = base / "root"
            result = sampler.sample_trajectories(pack_dirs=[pack])
            spec_b = importlib.util.spec_from_file_location("builder_mod", BUILDER)
            builder = importlib.util.module_from_spec(spec_b)
            spec_b.loader.exec_module(builder)
            rows, _stats = builder.build_corpus(root)
            self.assertEqual(sampler.render_jsonl(result.records), sampler.render_jsonl(rows))


class EmberSamplerLeakageTests(unittest.TestCase):
    def test_exact_unseen_prompt_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(td, dev=[_dev("d1", UNSEEN_PROMPT)],
                              unseen=[{"id": "u1", "prompt": UNSEEN_PROMPT}],
                              receipt=_receipt("d1"))
            result = sampler.sample_from_packs([pack])
            rejected = _rejections(result)
            self.assertIn("alpha-pack__dev__d1", rejected)
            self.assertTrue(rejected["alpha-pack__dev__d1"]["reason"].startswith("leakage_"))
            self.assertNotIn(UNSEEN_PROMPT, sampler.render_jsonl(result.records).decode())
            self.assertGreaterEqual(result.stats["leaked_blocked"], 1)

    def test_near_duplicate_trigram_rejected(self):
        near = UNSEEN_PROMPT[:-1] + "x"
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(td, dev=[_dev("d1", near)],
                              unseen=[{"id": "u1", "prompt": UNSEEN_PROMPT}],
                              receipt=_receipt("d1"))
            result = sampler.sample_from_packs([pack])
            rejected = _rejections(result)
            self.assertEqual(rejected["alpha-pack__dev__d1"]["reason"],
                             "leakage_trigram_jaccard")
            self.assertNotIn(near, sampler.render_jsonl(result.records).decode())

    def test_supplied_unseen_ids_hashes_prompts_exclude(self):
        rec = _valid_record()
        by_id = sampler.sample_candidate_records([rec], unseen_ids={"alpha-pack__dev__d1"})
        self.assertEqual(by_id.records, [])
        self.assertEqual(by_id.rejected[0]["reason"], "leakage_unseen_id")
        by_hash = sampler.sample_candidate_records([rec], unseen_hashes={rec["source_hash"]})
        self.assertEqual(by_hash.records, [])
        self.assertEqual(by_hash.rejected[0]["reason"], "leakage_unseen_hash")
        by_prompt = sampler.sample_candidate_records([rec], unseen_prompts=[rec["prompt"]])
        self.assertEqual(by_prompt.records, [])
        self.assertIn(by_prompt.rejected[0]["reason"], ("leakage_unseen_hash", "leakage_trigram_jaccard"))

    def test_assistant_containment_rejected(self):
        leaky = _valid_record(
            assistant="Oracle kind: exact. Note: " + UNSEEN_PROMPT.casefold())
        leaky = _reseal(leaky)
        result = sampler.sample_candidate_records([leaky], unseen_prompts=[UNSEEN_PROMPT])
        self.assertEqual(result.records, [])
        self.assertEqual(result.rejected[0]["reason"], "leakage_assistant_containment")

    def test_unseen_id_equal_to_record_id_rejected(self):
        rec = _valid_record(record_id="u-secret")
        result = sampler.sample_candidate_records([rec], unseen_ids={"u-secret"})
        self.assertEqual(result.records, [])
        self.assertEqual(result.rejected[0]["reason"], "leakage_unseen_id")


class EmberSamplerDedupAndOracleTests(unittest.TestCase):
    def test_dedup_by_trajectory_id_first_wins_deterministic(self):
        a = _valid_record(prompt="Explain semaphore queues for harbor cranes briefly.")
        b = _valid_record(prompt="A different but valid harbor prompt about cranes.")
        r1 = sampler.sample_candidate_records([a, b])
        r2 = sampler.sample_candidate_records([b, a])
        self.assertEqual(len(r1.records), 1)
        self.assertEqual(r1.records, r2.records)
        self.assertEqual(r1.stats["deduped"], 1)
        self.assertEqual(r1.rejected[0]["reason"], "duplicate_trajectory_id")
        self.assertFalse(r1.rejected[0]["oracle_verified"])
        self.assertEqual(len(sampler.deduplicate_by_trajectory_id([b, a, a])), 1)

    def test_missing_manifest_rejects_all_with_reason(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(td, dev=[_dev()], unseen=[], receipt=_receipt("d1"),
                              manifest="missing")
            result = sampler.sample_from_packs([pack])
            self.assertEqual(result.records, [])
            self.assertGreater(len(result.rejected), 0)
            for rej in result.rejected:
                self.assertTrue(rej["reason"].startswith("oracle_unverified:missing_manifest"), rej)
                self.assertFalse(rej["oracle_verified"])

    def test_invalid_manifests_rejected(self):
        cases = [
            ({"manifest": "raw"}, "malformed_json"),
            ({"manifest": "empty_slug"}, "slug_not_nonempty_string"),
            ({"slug_override": "other-pack"}, "slug_mismatch"),
        ]
        for kwargs, needle in cases:
            with self.subTest(needle=needle), tempfile.TemporaryDirectory() as td:
                pack = _make_pack(td, dev=[_dev()], unseen=[], receipt=_receipt("d1"), **kwargs)
                result = sampler.sample_from_packs([pack])
                self.assertEqual(result.records, [])
                reasons = [r["reason"] for r in result.rejected]
                self.assertTrue(any(needle in r for r in reasons), reasons)

    def test_missing_receipt_and_failed_verdict_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(pathlib.Path(td) / "a", dev=[_dev()], unseen=[], receipt=None)
            result = sampler.sample_from_packs([pack])
            rejected = _rejections(result)
            self.assertEqual(rejected["alpha-pack__dev__d1"]["reason"],
                             "oracle_unverified:no_receipt_verdict")
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(td, dev=[_dev()], unseen=[], receipt=_receipt("d1", passed=False))
            result = sampler.sample_from_packs([pack])
            rejected = _rejections(result)
            self.assertEqual(rejected["alpha-pack__dev__d1"]["reason"],
                             "oracle_unverified:verdict_failed")
            self.assertFalse(rejected["alpha-pack__dev__d1"]["oracle_verified"])

    def test_receipt_without_bench_evidence_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(td, dev=[], unseen=[], receipt=_receipt("ghost"))
            result = sampler.sample_from_packs([pack])
            rejected = _rejections(result)
            self.assertEqual(rejected["alpha-pack__dev__ghost"]["reason"],
                             "oracle_unverified:missing_bench_evidence")

    def test_supplied_false_flag_and_broken_hash_rejected(self):
        rec = _valid_record()
        flagged = dict(rec)
        flagged["oracle_verified"] = False
        r1 = sampler.sample_candidate_records([flagged])
        self.assertEqual(r1.records, [])
        self.assertEqual(r1.rejected[0]["reason"], "oracle_unverified:supplied_flag_false")
        good = sampler.sample_candidate_records([dict(rec, oracle_verified=True)])
        self.assertEqual(len(good.records), 1)
        self.assertNotIn("oracle_verified", good.records[0])

        tampered = _valid_record(prompt="Tampered prompt that changes the hash value here.")
        tampered["trajectory_hash"] = "0" * 64
        r2 = sampler.sample_candidate_records([tampered])
        self.assertEqual(r2.records, [])
        self.assertIn("trajectory_hash_mismatch", r2.rejected[0]["reason"])

        extra = _reseal(dict(_valid_record(), surprise="x"))
        r3 = sampler.sample_candidate_records([extra])
        self.assertEqual(r3.records, [])
        self.assertIn("field_set_mismatch", r3.rejected[0]["reason"])

    def test_empty_layer_rejected_but_dev_survives(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(td, dev=[_dev()], unseen=[], receipt=_receipt("d1"),
                              layers={"00-invariants": "   \n"})
            result = sampler.sample_from_packs([pack])
            rejected = _rejections(result)
            self.assertIn("alpha-pack__layer__00-invariants", rejected)
            self.assertIn("empty_layer_file", rejected["alpha-pack__layer__00-invariants"]["reason"])
            self.assertEqual([r["trajectory_id"] for r in result.records],
                             ["alpha-pack__dev__d1"])

    def test_no_pack_dir_and_missing_root_raise(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                sampler.sample_trajectories(pathlib.Path(td) / "nope")
            with self.assertRaises(ValueError):
                sampler.sample_trajectories()


class EmberSamplerCliTests(unittest.TestCase):
    def test_cli_roundtrip_check_and_determinism(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            for slug in ("zeta-pack", "alpha-pack"):
                _make_pack(root, slug, dev=[_dev()], unseen=[{"id": "u1", "prompt": UNSEEN_PROMPT}],
                           receipt=_receipt("d1"))
            out = base / "sample.jsonl"
            env = dict(os.environ)
            env["PYTHONHASHSEED"] = "123"
            cmd = [sys.executable, str(SCRIPT), "--root", str(root), "--out", str(out),
                   "--seed", "5"]
            proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(proc.stdout.startswith("EMBER_TRAJECTORY_SAMPLE_READY "), proc.stdout)
            self.assertIn("leaked_blocked=0", proc.stdout)
            first = out.read_bytes()
            proc2 = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertEqual(out.read_bytes(), first)
            rows = [json.loads(l) for l in first.decode("utf-8").splitlines() if l.strip()]
            self.assertEqual(len(rows), 4)
            self.assertEqual([r["trajectory_id"] for r in rows],
                             sorted(r["trajectory_id"] for r in rows))
            check = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--out", str(out),
                 "--seed", "5", "--check"],
                capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertIn("EMBER_TRAJECTORY_SAMPLE_CHECK_OK", check.stdout)

    def test_cli_pack_dir_mode_and_limit(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            pack = _make_pack(base, dev=[_dev()], unseen=[], receipt=_receipt("d1"))
            out = base / "one.jsonl"
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--pack-dir", str(pack), "--out", str(out),
                 "--seed", "2", "--limit", "1"],
                capture_output=True, text=True, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = out.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(rows), 1)
            self.assertEqual(set(json.loads(rows[0]).keys()), V2_FIELDS)

    def test_no_em_dash_in_owned_files(self):
        needle = chr(0x2014).encode("utf-8")
        for path in (SCRIPT, pathlib.Path(__file__)):
            data = path.read_bytes()
            self.assertNotIn(needle, data)


if __name__ == "__main__":
    unittest.main()
