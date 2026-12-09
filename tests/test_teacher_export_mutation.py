"""Mutation-resistance tests for the teacher export pipeline.

Targets sidora/export_teacher_sft.py, sidora/build_teacher_corpus_v2.py
and evals/teacher_corpus_gate.py.  Every expected hash and ordering is
recomputed here with independent hashlib/json/random code, never with a
production hash helper, so mutants are detected when they flip shuffle
ordering, swap train/dev splits, truncate hashes, drop records, alter a
pack slug, or mis-sort survivors.  Stdlib unittest only, hermetic
TemporaryDirectory fixtures.
"""

import hashlib
import importlib.util
import json
import pathlib
import random
import re
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXPORT_SCRIPT = ROOT / "sidora" / "export_teacher_sft.py"
V2_SCRIPT = ROOT / "sidora" / "build_teacher_corpus_v2.py"
GATE_SCRIPT = ROOT / "evals" / "teacher_corpus_gate.py"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


EXPORTER = _load("export_teacher_sft_mut", EXPORT_SCRIPT)
V2 = _load("build_teacher_corpus_v2_mut", V2_SCRIPT)
GATE = _load("teacher_corpus_gate_mut", GATE_SCRIPT)


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _norm(text):
    return re.sub(r"\s+", " ", text.strip().casefold())


def _dedup(text_i, text_r):
    return _sha(_norm(text_i) + "\x00" + _norm(text_r))


def _core_hash(core):
    return _sha(_canon({k: v for k, v in core.items() if k != "trajectory_hash"}))


# ---------------------------------------------------------------------------
# 1. Hash helper exactness (kills truncated-hash and separator mutants)
# ---------------------------------------------------------------------------

class HashHelperMutationTests(unittest.TestCase):
    def test_exporter_dedup_hash_exact_full_digest(self):
        expected = _sha("explain semaphore queues.\x00permits guard the queue.")
        got = EXPORTER.dedup_hash("  Explain   SEMAPHORE Queues. ", "Permits guard the queue.")
        self.assertEqual(got, expected)
        self.assertEqual(len(got), 64)
        self.assertEqual(len(expected), 64)
        # Swapped operands must give the swapped-operand digest, not this one.
        self.assertEqual(
            EXPORTER.dedup_hash("Permits guard the queue.", "Explain semaphore queues."),
            _sha("permits guard the queue.\x00explain semaphore queues."),
        )
        self.assertNotEqual(got, expected[:32])
        self.assertNotEqual(got, _sha("explain semaphore queues.permits guard the queue."))

    def test_exporter_canonical_json_exact(self):
        self.assertEqual(
            EXPORTER.canonical_json({"b": 7, "a": [3, 1]}),
            '{"a":[3,1],"b":7}',
        )
        self.assertEqual(V2.canonical_json({"z": 11, "m": 5}), '{"m":5,"z":11}')
        self.assertEqual(_canon({"b": 7, "a": [3, 1]}), '{"a":[3,1],"b":7}')

    def test_v2_source_and_trajectory_hash_exact(self):
        record = {"id": "d-7", "prompt": "Explain semaphore queues briefly.",
                  "oracle_kind": "python_exec", "oracle_spec": {"test_code": "assert True"}}
        expected_src = _sha(_canon(record))
        self.assertEqual(V2.source_hash(record), expected_src)
        self.assertEqual(len(V2.source_hash(record)), 64)
        core = {"id": "x", "pack": "alpha-pack", "n": 7}
        self.assertEqual(V2.compute_trajectory_hash(core), _sha(_canon(core)))
        with_hash = dict(core, trajectory_hash="f" * 64)
        # trajectory_hash key itself excluded, other keys included.
        self.assertEqual(V2.compute_trajectory_hash(with_hash), _sha(_canon(core)))
        self.assertNotEqual(V2.compute_trajectory_hash(core), _sha(_canon(with_hash)))

    def test_gate_compute_trajectory_hash_exact(self):
        core = {"id": "t-9", "pack": "alpha-pack", "split": "dev",
                "prompt": "Boundary prompt nine.", "oracle_outcome": True,
                "source_hash": _sha("source:t-9")}
        expected = _sha(_canon(core))
        self.assertEqual(GATE.compute_trajectory_hash(core), expected)
        self.assertEqual(len(GATE.compute_trajectory_hash(core)), 64)
        self.assertNotEqual(GATE.compute_trajectory_hash(core), expected[:16])


# ---------------------------------------------------------------------------
# 2. Exporter: exact shuffled order, splits, packs, stats, file+manifest bytes
# ---------------------------------------------------------------------------

def _export_row(row_id, pack, split, prompt, response, outcome="passed"):
    row = {"id": row_id, "pack": pack, "split": split, "prompt": prompt,
           "response": response, "oracle_outcome": outcome,
           "source_hash": _sha("src:" + row_id)}
    row["trajectory_hash"] = _sha(_canon(row))
    return row


SYSTEM = "You are an expert assistant. Follow the instruction precisely and answer correctly."


def _export_fixture():
    rows = [
        _export_row("e-01", "alpha-pack", "dev", "Explain semaphore queues for harbor cranes briefly.", "Semaphores guard harbor crane permits."),
        _export_row("e-02", "zeta-pack", "train", "Describe lunar greenhouse irrigation cycles clearly.", "Water cycles from condensate to roots."),
        _export_row("e-03", "alpha-pack", "train", "Summarize violet harbor lantern signals accurately.", "Lantern flashes encode harbor signals."),
        _export_row("e-04", "zeta-pack", "dev", "Trace amber canyon fossil layers outdoors.", "Fossil strata record canyon history."),
        _export_row("e-05", "alpha-pack", "dev", "List velvet telescope optics maintenance steps.", "Clean optics weekly with lint free cloth."),
        _export_row("e-06", "zeta-pack", "train", "Replay quantum lantern orbits slowly now.", "Lanterns orbit quantum engines slowly."),
        _export_row("e-fail", "alpha-pack", "dev", "Broken verdict prompt should drop out.", "This body must never ship.", outcome="failed"),
        _export_row("e-dup-b", "zeta-pack", "dev", "Explain semaphore queues for harbor cranes briefly.", "Semaphores guard harbor crane permits."),
        _export_row("e-leak", "alpha-pack", "dev", "Quantum lanterns orbit violet harbor surveillance engines.", "Leaked body must never ship."),
    ]
    unseen = ["Quantum lanterns orbit violet harbor surveillance engines."]
    return rows, unseen


def _expected_export(rows, unseen, seed):
    kept = []
    dropped = leaked = deduped = 0
    cands = []
    for row in rows:
        if row.get("oracle_outcome") not in ("passed", True):
            dropped += 1
            continue
        instr, resp = row["prompt"], row["response"]
        if _norm(instr) in {_norm(u) for u in unseen}:
            leaked += 1
            continue
        cands.append((_dedup(instr, resp), _canon(row), row, instr, resp))
    cands.sort(key=lambda t: (t[0], t[1]))
    seen = set()
    for h, _c, row, instr, resp in cands:
        if h in seen:
            deduped += 1
            continue
        seen.add(h)
        out = {"messages": [{"role": "system", "content": SYSTEM},
                            {"role": "user", "content": instr},
                            {"role": "assistant", "content": resp}],
               "dedup_hash": h}
        for key in ("id", "pack", "split"):
            if isinstance(row.get(key), str) and row[key].strip():
                out[key] = row[key]
        kept.append(out)
    shuffled = list(kept)
    random.Random(seed).shuffle(shuffled)
    stats = {"in": len(rows), "dropped": dropped, "leaked": leaked,
             "deduped": deduped, "out": len(shuffled)}
    return shuffled, stats


class ExporterMutationTests(unittest.TestCase):
    def test_exact_shuffled_order_and_stats_seed42(self):
        rows, unseen = _export_fixture()
        expected, exp_stats = _expected_export(rows, unseen, 42)
        # Fixture sanity: 6 survivors, exact hand-counted stats.
        self.assertEqual(exp_stats, {"in": 9, "dropped": 1, "leaked": 1, "deduped": 1, "out": 6})
        self.assertEqual(len(expected), 6)
        got, stats = EXPORTER.convert_records(rows, unseen, seed=42)
        self.assertEqual(stats, exp_stats)
        # Exact list order kills flipped-shuffle, no-shuffle, reversed mutants.
        self.assertEqual(got, expected)
        self.assertEqual([r["id"] for r in got], [r["id"] for r in expected])
        # Exact dedup hashes (full 64 hex), pack and split provenance.
        for row in got:
            self.assertEqual(len(row["dedup_hash"]), 64)
            self.assertEqual(row["dedup_hash"],
                             _dedup(row["messages"][1]["content"], row["messages"][2]["content"]))
        by_id = {r["id"]: r for r in got}
        self.assertEqual(set(by_id), {"e-01", "e-02", "e-03", "e-04", "e-05", "e-06"})
        # Split swap mutant: train rows must stay train, dev stay dev.
        self.assertEqual(by_id["e-02"]["split"], "train")
        self.assertEqual(by_id["e-02"]["pack"], "zeta-pack")
        self.assertEqual(by_id["e-03"]["split"], "train")
        self.assertEqual(by_id["e-01"]["split"], "dev")
        self.assertEqual(by_id["e-01"]["pack"], "alpha-pack")
        self.assertEqual(by_id["e-04"]["pack"], "zeta-pack")

    def test_seed43_exact_order_differs_and_honours_seed(self):
        rows, unseen = _export_fixture()
        exp42, _ = _expected_export(rows, unseen, 42)
        exp43, _ = _expected_export(rows, unseen, 43)
        self.assertNotEqual([r["id"] for r in exp42], [r["id"] for r in exp43],
                            "fixture seeds 42/43 must produce distinct orders")
        got43, stats43 = EXPORTER.convert_records(rows, unseen, seed=43)
        self.assertEqual(got43, exp43)
        self.assertEqual(stats43, {"in": 9, "dropped": 1, "leaked": 1, "deduped": 1, "out": 6})

    def test_input_order_reversal_does_not_change_output(self):
        rows, unseen = _export_fixture()
        expected, _ = _expected_export(rows, unseen, 42)
        got_rev, _ = EXPORTER.convert_records(list(reversed(rows)), unseen, seed=42)
        self.assertEqual(got_rev, expected)
        # Caller rows unmutated by conversion.
        self.assertEqual([r["id"] for r in rows],
                         ["e-01", "e-02", "e-03", "e-04", "e-05", "e-06", "e-fail", "e-dup-b", "e-leak"])

    def test_export_file_bytes_and_manifest_exact(self):
        rows, unseen = _export_fixture()
        expected, exp_stats = _expected_export(rows, unseen, 42)
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            inp = base / "teacher.jsonl"
            inp.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
            unseen_b = base / "b-unseen.jsonl"
            unseen_a = base / "a-unseen.jsonl"
            unseen_b.write_text(json.dumps({"id": "u1", "prompt": unseen[0]}) + "\n", encoding="utf-8")
            unseen_a.write_text(json.dumps({"id": "u2", "prompt": "Velvet telescopes photograph amber canyon fossils remotely."}) + "\n", encoding="utf-8")
            out = base / "sft.jsonl"
            manifest = EXPORTER.export_teacher_sft(inp, out, [unseen_b, unseen_a], seed=42)
            exp_bytes = "".join(_canon(r) + "\n" for r in expected).encode("utf-8")
            self.assertEqual(out.read_bytes(), exp_bytes)
            self.assertEqual(manifest, {
                "seed": 42, "in": 9, "dropped": 1, "leaked": 1, "deduped": 1, "out": 6,
                "counts": exp_stats, "output_file": "sft.jsonl", "input_file": "teacher.jsonl",
                "unseen_files": ["a-unseen.jsonl", "b-unseen.jsonl"],
                "output_sha256": _sha_bytes(exp_bytes),
            })
            sidecar = json.loads(pathlib.Path(str(out) + ".stats.json").read_text(encoding="utf-8"))
            self.assertEqual(sidecar, manifest)
            self.assertEqual(len(manifest["output_sha256"]), 64)

    def test_render_sft_jsonl_exact_bytes(self):
        row = {"id": "r-7", "pack": "alpha-pack", "split": "train", "dedup_hash": "a" * 64,
               "messages": [{"role": "system", "content": "sys"},
                            {"role": "user", "content": "usr"},
                            {"role": "assistant", "content": "ans"}]}
        expected = (_canon(row) + "\n").encode("utf-8")
        self.assertEqual(EXPORTER.render_sft_jsonl([row]), expected)
        self.assertEqual(EXPORTER.render_sft_jsonl([]), b"")


# ---------------------------------------------------------------------------
# 3. V2 builder: exact rows, trajectory order, slugs, hashes, dropped/leaked
# ---------------------------------------------------------------------------

ALPHA_LAYERS = {"00-persona": "# Persona\n\nAlpha persona body for harbor cranes.\n",
                "01-rules": "# Rules\n\n- Alpha rule eleven.\n- Alpha rule seven.\n"}
ZETA_LAYERS = {"00-persona": "# Persona\n\nZeta persona body for lunar drills.\n"}
UNSEEN_PROMPT = "Quantum lanterns orbit violet harbor surveillance engines."


def _make_pack(root, slug, layers, dev, unseen, receipt):
    pack = pathlib.Path(root) / slug
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    (pack / "manifest.json").write_text(json.dumps({"slug": slug}), encoding="utf-8")
    (pack / "bench" / "dev.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in dev), encoding="utf-8")
    (pack / "bench" / "unseen.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in unseen), encoding="utf-8")
    (pack / "EVAL-RECEIPT-dev.json").write_text(json.dumps(receipt), encoding="utf-8")
    for stem, body in layers.items():
        p = pack / "layers" / (stem + ".md")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    return pack


def _v2_root(base):
    root = pathlib.Path(base) / "incodas"
    alpha_dev = [
        {"id": "d-7", "prompt": "Explain semaphore queues for harbor cranes briefly.",
         "oracle_kind": "python_exec", "oracle_spec": {"test_code": "assert True"}},
        {"id": "d-3", "prompt": "Describe lunar greenhouse irrigation cycles clearly.",
         "oracle_kind": "python_exec", "oracle_spec": {"test_code": "assert True"}},
        {"id": "d-9", "prompt": "Failed verdict prompt about violet lanterns should vanish.",
         "oracle_kind": "python_exec", "oracle_spec": {"test_code": "assert True"}},
        {"id": "d-1", "prompt": UNSEEN_PROMPT,
         "oracle_kind": "python_exec", "oracle_spec": {"test_code": "assert True"}},
    ]
    unseen = [{"id": "u-1", "prompt": UNSEEN_PROMPT, "oracle_kind": "python_exec",
               "oracle_spec": {"test_code": "assert True"}}]
    receipt = {"adapted": {"results": [
        {"id": "d-7", "passed": True, "detail": "ok", "infra_error": False},
        {"id": "d-1", "passed": True, "detail": "ok", "infra_error": False},
        {"id": "d-9", "passed": False, "detail": "bad", "infra_error": False},
        {"id": "d-3", "passed": True, "detail": "ok", "infra_error": False},
    ]}}
    _make_pack(root, "zeta-pack", ZETA_LAYERS,
               [{"id": "e-5", "prompt": "Summarize amber canyon fossils remotely now.",
                 "oracle_kind": "python_exec", "oracle_spec": {"test_code": "assert True"}}],
               unseen,
               {"adapted": {"results": [{"id": "e-5", "passed": True, "detail": "ok", "infra_error": False}]}})
    _make_pack(root, "alpha-pack", ALPHA_LAYERS, alpha_dev, unseen, receipt)
    return root


def _expected_v2_rows():
    def ctx_hash(layers):
        pairs = [[stem, _sha(body.strip())] for stem, body in sorted(layers.items())]
        return _sha(_canon(pairs))

    def system(slug):
        return ("You are Ember+InCoDa, an oracle-verified teacher for the %s pack "
                "in the mogos/incodas repository. Follow the pack layers exactly, "
                "satisfy the mechanical oracle, and return only the requested artifact." % slug)

    def dev_row(slug, record, layers, ctx):
        stems = tuple(sorted(layers))
        assistant = (
            "Oracle kind: %s. Oracle verdict: passed (score 1.0, detail: ok).\n"
            "Satisfy this mechanical oracle spec exactly:\n%s\n"
            "Apply the %s pack invariants (layers: %s) and return only the requested artifact."
            % (record["oracle_kind"], _canon(record.get("oracle_spec", {})), slug, ", ".join(stems)))
        tid = "%s__dev__%s" % (slug, record["id"])
        core = {"id": tid, "trajectory_id": tid, "pack": slug, "pack_slug": slug,
                "split": "dev", "kind": "dev_task", "record_id": record["id"],
                "prompt": record["prompt"],
                "messages": [{"role": "system", "content": system(slug)},
                             {"role": "user", "content": record["prompt"]},
                             {"role": "assistant", "content": assistant}],
                "oracle_kind": record["oracle_kind"], "oracle_outcome": "passed",
                "oracle_verdict": "passed", "oracle_score": 1.0, "oracle_detail": "ok",
                "source_hash": _sha(_canon(record)), "pack_context_hash": ctx}
        core["trajectory_hash"] = _core_hash(core)
        return core

    def layer_row(slug, stem, body, ctx):
        stripped = body.strip()
        headings = [ln.strip() for ln in stripped.splitlines() if ln.lstrip().startswith("#")]
        prompt = ("Apply the MOGOS %s specification (%s) cleanly and state its "
                  "non-negotiable engineering invariants: %s" % (slug, stem, "; ".join(headings) or stem))
        tid = "%s__layer__%s" % (slug, stem)
        core = {"id": tid, "trajectory_id": tid, "pack": slug, "pack_slug": slug,
                "split": "dev", "kind": "layer_rule", "record_id": stem, "prompt": prompt,
                "messages": [{"role": "system", "content": system(slug)},
                             {"role": "user", "content": prompt},
                             {"role": "assistant", "content": stripped}],
                "oracle_kind": "incoda_layer", "oracle_outcome": "passed",
                "oracle_verdict": "passed", "oracle_score": 1.0, "oracle_detail": "layer_rule",
                "source_hash": _sha(stripped), "pack_context_hash": ctx}
        core["trajectory_hash"] = _core_hash(core)
        return core

    rows = []
    actx, zctx = ctx_hash(ALPHA_LAYERS), ctx_hash(ZETA_LAYERS)
    rows.append(dev_row("alpha-pack", {"id": "d-7", "prompt": "Explain semaphore queues for harbor cranes briefly.",
                                       "oracle_kind": "python_exec", "oracle_spec": {"test_code": "assert True"}}, ALPHA_LAYERS, actx))
    rows.append(dev_row("alpha-pack", {"id": "d-3", "prompt": "Describe lunar greenhouse irrigation cycles clearly.",
                                       "oracle_kind": "python_exec", "oracle_spec": {"test_code": "assert True"}}, ALPHA_LAYERS, actx))
    for stem in sorted(ALPHA_LAYERS):
        rows.append(layer_row("alpha-pack", stem, ALPHA_LAYERS[stem], actx))
    rows.append(dev_row("zeta-pack", {"id": "e-5", "prompt": "Summarize amber canyon fossils remotely now.",
                                      "oracle_kind": "python_exec", "oracle_spec": {"test_code": "assert True"}}, ZETA_LAYERS, zctx))
    for stem in sorted(ZETA_LAYERS):
        rows.append(layer_row("zeta-pack", stem, ZETA_LAYERS[stem], zctx))
    rows.sort(key=lambda r: r["trajectory_id"])
    return rows


EXPECTED_V2_IDS = [
    "alpha-pack__dev__d-3",
    "alpha-pack__dev__d-7",
    "alpha-pack__layer__00-persona",
    "alpha-pack__layer__01-rules",
    "zeta-pack__dev__e-5",
    "zeta-pack__layer__00-persona",
]


class V2BuilderMutationTests(unittest.TestCase):
    def test_exact_rows_slugs_splits_hashes_and_order(self):
        with tempfile.TemporaryDirectory() as td:
            root = _v2_root(td)
            trajs, stats = V2.build_corpus(pathlib.Path(root), seed=0)
            expected = _expected_v2_rows()
            self.assertEqual([t["trajectory_id"] for t in expected], EXPECTED_V2_IDS)
            self.assertEqual(trajs, expected)
            self.assertEqual([t["trajectory_id"] for t in trajs], EXPECTED_V2_IDS)
            self.assertEqual(stats, {"leaked_blocked": 1, "packs": ["alpha-pack", "zeta-pack"]})
            for row in trajs:
                self.assertEqual(len(row["trajectory_hash"]), 64)
                self.assertEqual(len(row["source_hash"]), 64)
                self.assertEqual(len(row["pack_context_hash"]), 64)
                self.assertEqual(row["trajectory_hash"], _core_hash(row))
                self.assertEqual(row["split"], "dev")  # train/unseen swap mutant dies
                self.assertEqual(row["pack"], row["pack_slug"])
                self.assertIn(row["pack_slug"], ("alpha-pack", "zeta-pack"))
                self.assertTrue(row["trajectory_id"].startswith(row["pack_slug"] + "__"))
                self.assertIn(row["pack_slug"], row["messages"][0]["content"])
            # Exact rendered bytes from independent canonical form.
            exp_bytes = "".join(_canon(r) + "\n" for r in expected).encode("utf-8")
            self.assertEqual(V2.render_jsonl(trajs), exp_bytes)

    def test_dropped_failed_and_leaked_records_absent_exactly(self):
        with tempfile.TemporaryDirectory() as td:
            root = _v2_root(td)
            trajs, stats = V2.build_corpus(pathlib.Path(root), seed=99)
            ids = [t["trajectory_id"] for t in trajs]
            self.assertEqual(ids, EXPECTED_V2_IDS)
            self.assertNotIn("alpha-pack__dev__d-9", ids)  # failed receipt dropped
            self.assertNotIn("alpha-pack__dev__d-1", ids)  # unseen-leaked dropped
            self.assertEqual(len(trajs), 6)
            self.assertEqual(stats["leaked_blocked"], 1)
            blob = _canon(trajs)
            self.assertNotIn("Failed verdict prompt", blob)
            self.assertNotIn(UNSEEN_PROMPT, blob)

    def test_seed_never_shuffles_order(self):
        with tempfile.TemporaryDirectory() as td:
            root = _v2_root(td)
            a, _ = V2.build_corpus(pathlib.Path(root), seed=0)
            b, _ = V2.build_corpus(pathlib.Path(root), seed=12345)
            self.assertEqual(a, b)
            self.assertEqual([t["trajectory_id"] for t in b], EXPECTED_V2_IDS)

    def test_altered_manifest_slug_rejected_exactly(self):
        with tempfile.TemporaryDirectory() as td:
            root = _v2_root(td)
            man = pathlib.Path(root) / "alpha-pack" / "manifest.json"
            man.write_text(json.dumps({"slug": "alpha-pakc"}), encoding="utf-8")
            with self.assertRaises(ValueError) as cm:
                V2.build_corpus(pathlib.Path(root), seed=0)
            self.assertIn("alpha-pakc", str(cm.exception))
            self.assertIn("alpha-pack", str(cm.exception))


# ---------------------------------------------------------------------------
# 4. Gate: exact counts, pass-rate boundary, split leakage, truncated hash
# ---------------------------------------------------------------------------

def _gate_row(row_id, pack, split, prompt, passed, source=None):
    row = {"id": row_id, "pack": pack, "split": split, "prompt": prompt,
           "oracle_outcome": passed,
           "source_hash": _sha(source if source is not None else "source:" + row_id)}
    row["trajectory_hash"] = _sha(_canon(row))
    return row


def _write_gate(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    return path


class GateMutationTests(unittest.TestCase):
    def test_pass_rate_boundary_nine_of_ten_passes_eight_fails(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            def corpus(n_pass, name):
                rows = []
                for i in range(10):
                    rows.append(_gate_row("g-%03d" % i, "alpha-pack", "dev",
                                          "Gate boundary prompt number %d." % i, i < n_pass))
                return _write_gate(base / name, rows)
            p9, p8 = corpus(9, "nine.jsonl"), corpus(8, "eight.jsonl")
            r9 = GATE.evaluate_corpus([p9])
            self.assertEqual(r9["exit_code"], 0)
            self.assertEqual(r9["ok"], True)
            self.assertEqual(r9["counts"], {"pass": 9, "fail": 1, "corrupt": 0, "total": 10})
            self.assertEqual(r9["oracle_pass_rate"], 0.9)
            self.assertEqual(r9["gates"]["oracle_pass_rate"]["passed"], True)
            self.assertEqual(r9["total_rows"], 10)
            r8 = GATE.evaluate_corpus([p8])
            self.assertEqual(r8["exit_code"], 1)
            self.assertEqual(r8["counts"], {"pass": 8, "fail": 2, "corrupt": 0, "total": 10})
            self.assertEqual(r8["oracle_pass_rate"], 0.8)
            self.assertEqual(r8["gates"]["oracle_pass_rate"]["passed"], False)
            self.assertEqual([r["id"] for r in r9["records"]],
                             ["g-%03d" % i for i in range(10)])

    def test_truncated_trajectory_hash_fails_determinism_exactly(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            good = _gate_row("t-ok", "alpha-pack", "dev", "Clean gate prompt stays.", True)
            trunc = _gate_row("t-trunc", "alpha-pack", "dev", "Truncated hash prompt here.", True)
            trunc["trajectory_hash"] = trunc["trajectory_hash"][:32]
            self.assertEqual(len(trunc["trajectory_hash"]), 32)
            path = _write_gate(base / "trunc.jsonl", [good, trunc])
            report = GATE.evaluate_corpus([path])
            self.assertEqual(report["exit_code"], 1)
            self.assertEqual(report["ok"], False)
            self.assertEqual(report["total_rows"], 2)
            self.assertEqual(report["gates"]["determinism"]["passed"], False)
            fields = [(e["field"], e["id"]) for e in report["determinism_errors"]
                      if e["code"] == "invalid_determinism_field"]
            self.assertIn(("trajectory_hash", "t-trunc"), fields)
            self.assertNotIn(("source_hash", "t-trunc"), fields)
            self.assertEqual(report["counts"]["corrupt"], 1)
            self.assertEqual(report["counts"]["pass"], 1)

    def test_swapped_train_dev_splits_expose_source_hash_leakage(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            shared_src = _sha("shared-source-payload")
            rows = [
                _gate_row("s-001", "alpha-pack", "train", "Train split prompt about canyons.", True, source="shared-source-payload"),
                _gate_row("s-002", "alpha-pack", "dev", "Dev split prompt about harbors.", True, source="shared-source-payload"),
                _gate_row("s-003", "alpha-pack", "dev", "Unique dev prompt about violins.", True),
            ]
            self.assertEqual(rows[0]["source_hash"], shared_src)
            path = _write_gate(base / "leak.jsonl", rows)
            report = GATE.evaluate_corpus([path])
            self.assertEqual(report["exit_code"], 1)
            self.assertEqual(report["cross_split_leakage"]["source_hashes"], [shared_src])
            self.assertEqual(report["cross_split_leakage"]["ids"], [])
            self.assertEqual(report["cross_split_leakage"]["count"], 1)
            self.assertEqual(report["gates"]["leakage"]["entries"],
                             [{"kind": "source_hash", "key": shared_src, "splits": ["dev", "train"]}])
            self.assertEqual(report["gates"]["dev_unseen_leakage"]["passed"], True)
            self.assertEqual(report["counts"], {"pass": 3, "fail": 0, "corrupt": 0, "total": 3})

    def test_dev_unseen_prompt_swap_detected_with_exact_prompt_hash(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = [
                _gate_row("u-001", "alpha-pack", "dev", "Identical cross split prompt text.", True),
                _gate_row("u-002", "alpha-pack", "unseen", "identical   cross split prompt TEXT.", True),
            ]
            exp_ph = _sha("identical cross split prompt text.")
            path = _write_gate(base / "du.jsonl", rows)
            report = GATE.evaluate_corpus([path])
            self.assertEqual(report["exit_code"], 1)
            self.assertEqual(report["cross_split_leakage"]["prompt_hashes"], [exp_ph])
            self.assertEqual(report["dev_unseen_leakage"]["count"], 1)
            self.assertEqual(report["gates"]["leakage"]["passed"], False)

    def test_dropped_record_mutant_killed_by_exact_total_and_ids(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = [_gate_row("only-%d" % i, "zeta-pack", "unseen",
                              "Unique unseen prompt entry %d." % i, True) for i in (7, 3, 11)]
            path = _write_gate(base / "three.jsonl", rows)
            report = GATE.evaluate_corpus([path])
            self.assertEqual(report["total_rows"], 3)
            self.assertEqual(report["counts"], {"pass": 3, "fail": 0, "corrupt": 0, "total": 3})
            self.assertEqual([r["id"] for r in report["records"]], ["only-7", "only-3", "only-11"])
            again = GATE.evaluate_corpus([path])
            self.assertEqual(again, report)
            self.assertEqual(GATE.render_report(again), GATE.render_report(report))
            self.assertEqual(len(GATE.render_report(report)), len(GATE.render_report(again)))


if __name__ == "__main__":
    unittest.main()
