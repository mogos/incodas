"""Seeded adversarial leakage fuzz tests for the teacher pipeline.

Complements (does not duplicate) test_teacher_pipeline_fuzz.py,
test_teacher_corpus_gate.py, test_teacher_corpus_v2_determinism.py and
test_teacher_trajectory_export.py: those cover fixed happy paths, one
near-duplicate clone, and one duplicate id each.  Here a seeded
random.Random drives many generated rows across three modules at once
(evals/teacher_corpus_gate.py, sidora/export_teacher_sft.py,
sidora/build_teacher_corpus_v2.py) and every expected leak set, blocked
count, survivor set, and stats dict is recomputed independently in this
file from first principles (normalized hashes, trigram Jaccard,
containment, canonical-JSON dedup ordering), never by calling the
module under test to predict itself.

Behaviours pinned exactly as the current code specifies them, including
the places where modules deliberately differ:

* Gate: cross-split leakage is exact-key only (canonical id, source_hash,
  normalized prompt hash seen in more than one split).  A substring
  superset prompt is not a gate leak.  Same-split duplicates trip
  duplicate_ids / duplicate hash checks but not the leakage gate.
  Stale hash metadata (any field mutated without rehashing) is corrupt
  hash_mismatch; rehashed pack_slug or pack_context_hash values are
  accepted by the gate (it binds hash integrity, not slug semantics),
  while a rehashed malformed source_hash fails only determinism.
* Export: oracle gate runs before the leakage fence, so a failing
  oracle row with an unseen prompt counts as dropped, not leaked.
  The fence sees only the instruction (response containment is kept),
  and a long superset instruction under the 0.70 trigram threshold is
  kept.  Provenance carries only string id/pack/split, verbatim.
* v2 builder: manifest slug must match the pack directory (missing
  slug falls back to the directory name).  The fence blocks exact
  normalized prompts, trigram Jaccard >= 0.70 prompts, and candidates
  whose assistant content contains a normalized unseen prompt (via
  oracle_spec for dev rows, via layer body for layer rows).  Reusing
  an unseen bench id for a distinct dev prompt is not by itself
  blocked, because the fence is prompt based; emitted rows are dev
  split only and carry matching pack/pack_slug plus recomputable
  source, pack-context, and trajectory hashes.

Stdlib only, hermetic temp directories, fixed seeds throughout.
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
SEED = 20240229


def _load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GATE = _load("teacher_corpus_gate_leakfuzz", "evals/teacher_corpus_gate.py")
EXPORT = _load("export_teacher_sft_leakfuzz", "sidora/export_teacher_sft.py")
V2 = _load("build_teacher_corpus_v2_leakfuzz", "sidora/build_teacher_corpus_v2.py")

# Independent reimplementation of every primitive used for expectations.
def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _norm(text):
    return re.sub(r"\s+", " ", text.strip().casefold())


def _prompt_hash(text):
    return _sha(_norm(text))


def _trigrams(text):
    normalized = _norm(text)
    if len(normalized) < 3:
        return {normalized} if normalized else set()
    return {normalized[i:i + 3] for i in range(len(normalized) - 2)}


def _jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def _traj_hash(row):
    payload = {k: v for k, v in row.items() if k != "trajectory_hash"}
    return _sha(_canon(payload))


def _rehash(row):
    row = dict(row)
    row.pop("trajectory_hash", None)
    row["trajectory_hash"] = _traj_hash(row)
    return row


def _gate_row(row_id, split, prompt, source_text=None, **extra):
    row = {
        "id": row_id,
        "pack": "alpha-pack",
        "split": split,
        "prompt": prompt,
        "oracle_outcome": True,
        "source_hash": _sha(source_text if source_text is not None else "src:" + row_id),
    }
    row.update(extra)
    return _rehash(row)


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return path


def _expected_gate_leaks(rows):
    """Group id/source_hash/prompt_hash by split; leak means >1 split."""
    groups = {}
    id_counts = {}
    for row in rows:
        split = row["split"].strip().lower()
        for kind, key in (("id", row["id"]),
                          ("source_hash", row["source_hash"]),
                          ("prompt_hash", _prompt_hash(row["prompt"]))):
            groups.setdefault((kind, key), set()).add(split)
        id_counts[row["id"]] = id_counts.get(row["id"], 0) + 1
    leaking = [
        {"kind": kind, "key": key, "splits": sorted(splits)}
        for (kind, key), splits in sorted(groups.items())
        if len(splits) > 1
    ]
    return {
        "entries": leaking,
        "ids": sorted(e["key"] for e in leaking if e["kind"] == "id"),
        "source_hashes": sorted(e["key"] for e in leaking if e["kind"] == "source_hash"),
        "prompt_hashes": sorted(e["key"] for e in leaking if e["kind"] == "prompt_hash"),
        "duplicate_ids": sorted(r for r, n in id_counts.items() if n > 1),
        "dev_unseen": [e for e in leaking if {"dev", "unseen"} <= set(e["splits"])],
    }


TOPICS = ["amber canyons", "violet harbors", "lunar greenhouses", "harbor cranes",
          "semaphore queues", "quantum lanterns", "velvet telescopes", "granite aqueducts"]


def _unique_prompt(rng, tag):
    return "Prompt %s about %s in sector %d with detail %d." % (
        tag, rng.choice(TOPICS), rng.randint(100, 999), rng.randint(1000, 9999))


class GateLeakageFuzzTests(unittest.TestCase):
    def _evaluate(self, rows, name="corpus.jsonl"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = _write_jsonl(pathlib.Path(tmp.name) / name, rows)
        return GATE.evaluate_corpus([path])

    def test_randomized_cross_split_leak_sets_match_independent_recomputation(self):
        rng = random.Random(SEED)
        rows = []
        splits = ["dev", "train", "unseen"]
        for i in range(12):
            rows.append(_gate_row("g-%02d" % i, splits[i % 3], _unique_prompt(rng, "clean%d" % i)))
        dev_row, train_row, unseen_row = rows[0], rows[1], rows[2]
        # One leak of each kind, each rehashed so only leakage can fail.
        rows.append(_gate_row(dev_row["id"], "train", _unique_prompt(rng, "idclone")))
        rows.append(_gate_row("g-src", "unseen", _unique_prompt(rng, "srcclone"),
                              source_text="src:" + train_row["id"]))
        rows[-1]["source_hash"] = train_row["source_hash"]
        rows[-1] = _rehash(rows[-1])
        rows.append(_gate_row("g-prompt", "train",
                              "  " + unseen_row["prompt"].upper().replace(" ", "   ") + "  "))
        rows.append(_gate_row(dev_row["id"], "unseen", _unique_prompt(rng, "devunseen")))
        # Sanity: fixture hashes use the same canonical spelling as gate.
        for row in rows:
            self.assertEqual(row["trajectory_hash"], GATE.compute_trajectory_hash(row))
        expected = _expected_gate_leaks(rows)
        self.assertGreaterEqual(len(expected["entries"]), 4)
        report = self._evaluate(rows)
        self.assertEqual(report["exit_code"], 1)
        self.assertFalse(report["ok"])
        leak = report["cross_split_leakage"]
        self.assertEqual(leak["ids"], expected["ids"])
        self.assertIn(dev_row["id"], leak["ids"])
        self.assertEqual(leak["source_hashes"], expected["source_hashes"])
        self.assertEqual(leak["prompt_hashes"], expected["prompt_hashes"])
        self.assertEqual(leak["entries"], expected["entries"])
        self.assertEqual(leak["count"], len(expected["entries"]))
        self.assertEqual(report["gates"]["dev_unseen_leakage"]["entries"], expected["dev_unseen"])
        self.assertGreaterEqual(len(expected["dev_unseen"]), 1)
        self.assertEqual(report["duplicate_ids"], expected["duplicate_ids"])
        self.assertFalse(report["gates"]["leakage"]["passed"])
        self.assertFalse(report["gates"]["duplicate_ids"]["passed"])
        # Every row is otherwise a clean pass: schema and pass rate hold.
        self.assertTrue(report["gates"]["schema"]["passed"], report["records"])
        self.assertEqual(report["counts"]["corrupt"], 0)
        # Shuffling file order changes nothing in the leak report.
        shuffled = list(rows)
        random.Random(SEED + 1).shuffle(shuffled)
        report2 = self._evaluate(shuffled)
        self.assertEqual(report2["cross_split_leakage"], leak)
        self.assertEqual(report2["duplicate_ids"], report["duplicate_ids"])

    def test_same_split_duplicates_are_not_cross_split_leakage(self):
        rng = random.Random(SEED + 2)
        base = _gate_row("s-1", "dev", _unique_prompt(rng, "sameone"))
        prompt_dup = _gate_row("s-2", "dev", " " + base["prompt"].upper() + " ")
        report = self._evaluate([base, prompt_dup])
        self.assertEqual(report["exit_code"], 0, report)
        self.assertEqual(report["cross_split_leakage"]["count"], 0)
        # Same id twice in one split: duplicate_ids fires, leakage does not.
        id_dup = _gate_row("s-1", "dev", _unique_prompt(rng, "sametwo"))
        report2 = self._evaluate([base, id_dup])
        self.assertEqual(report2["exit_code"], 1)
        self.assertEqual(report2["duplicate_ids"], ["s-1"])
        self.assertEqual(report2["cross_split_leakage"]["count"], 0)
        self.assertTrue(report2["gates"]["leakage"]["passed"])

    def test_substring_superset_prompt_is_not_a_gate_leak(self):
        rng = random.Random(SEED + 3)
        base = _gate_row("sub-1", "dev", _unique_prompt(rng, "subone"))
        superset = _gate_row("sub-2", "train",
                             base["prompt"] + " Extra trailing words about quantum lanterns orbit.") 
        report = self._evaluate([base, superset])
        self.assertEqual(report["exit_code"], 0, report)
        self.assertEqual(report["cross_split_leakage"]["count"], 0)

    def test_mutated_slug_and_hash_metadata_stale_vs_rehashed(self):
        rng = random.Random(SEED + 4)
        base = _gate_row("m-1", "dev", _unique_prompt(rng, "metaone"))
        other = _gate_row("m-2", "train", _unique_prompt(rng, "metatwo"))

        def codes(report):
            return [e["code"] for e in report["determinism_errors"]]

        # Stale mutations: byte change without rehash is corrupt everywhere.
        for field, value in (("pack_slug", "evil-pack"),
                             ("pack_context_hash", "0" * 64),
                             ("pack", "evil-pack"),
                             ("split", "train")):
            mutated = dict(base)
            mutated[field] = value
            report = self._evaluate([mutated, other])
            self.assertEqual(report["exit_code"], 1, (field, report))
            self.assertIn("hash_mismatch", codes(report), field)
            self.assertEqual(report["records"][0]["verdict"], "corrupt", field)
            self.assertIn("hash_mismatch", report["records"][0]["reasons"], field)
        # Rehashed slug/context mutations: gate binds integrity, not semantics.
        for field, value in (("pack_slug", "evil-pack"),
                             ("pack_context_hash", "0" * 64),
                             ("pack", "evil-pack")):
            mutated = _rehash(dict(base, **{field: value}))
            report = self._evaluate([mutated, other])
            self.assertEqual(report["exit_code"], 0, (field, report))
            self.assertEqual(report["counts"]["corrupt"], 0, field)
        # One flipped hex char in trajectory_hash (still hex64): mismatch.
        flipped = dict(base)
        first = flipped["trajectory_hash"][0]
        flipped["trajectory_hash"] = ("0" if first != "0" else "1") + flipped["trajectory_hash"][1:]
        report = self._evaluate([flipped, other])
        self.assertIn("hash_mismatch", codes(report))
        self.assertEqual(report["records"][0]["verdict"], "corrupt")
        # Uppercase trajectory_hash: format failure at both grader and gate.
        upper = dict(base, trajectory_hash=base["trajectory_hash"].upper())
        # Guard the (astronomically unlikely) all-digit hash where upper is a no-op.
        if upper["trajectory_hash"] == base["trajectory_hash"]:
            upper["trajectory_hash"] = "A" + upper["trajectory_hash"][1:]
        report = self._evaluate([upper, other])
        self.assertEqual(report["records"][0]["verdict"], "corrupt")
        self.assertIn("invalid_hash_format", report["records"][0]["reasons"][0])
        self.assertIn("invalid_determinism_field", codes(report))
        # Rehashed malformed source_hash: grader passes, determinism gate fails.
        for bad_source in (base["source_hash"].upper(), "abc", "z" * 64):
            if bad_source == base["source_hash"]:
                bad_source = "A" + bad_source[1:]
            mutated = _rehash(dict(base, source_hash=bad_source))
            report = self._evaluate([mutated, other])
            self.assertEqual(report["exit_code"], 1, bad_source)
            self.assertTrue(report["gates"]["schema"]["passed"], bad_source)
            self.assertFalse(report["gates"]["determinism"]["passed"], bad_source)
            self.assertIn("invalid_determinism_field", codes(report))
            self.assertEqual([e["field"] for e in report["determinism_errors"]], ["source_hash"])

    def test_unseen_source_hash_entering_train_split_flagged(self):
        rng = random.Random(SEED + 5)
        unseen = _gate_row("u-1", "unseen", _unique_prompt(rng, "unseenone"))
        # Train row reusing both the unseen source hash and prompt hash.
        train = _gate_row("t-9", "train", unseen["prompt"].upper(),
                          source_text="src:u-1")
        train["source_hash"] = unseen["source_hash"]
        train = _rehash(train)
        expected = _expected_gate_leaks([unseen, train])
        self.assertEqual(expected["source_hashes"], [unseen["source_hash"]])
        self.assertEqual(expected["prompt_hashes"], [_prompt_hash(unseen["prompt"])])
        report = self._evaluate([unseen, train])
        self.assertEqual(report["cross_split_leakage"]["source_hashes"], expected["source_hashes"])
        self.assertEqual(report["cross_split_leakage"]["prompt_hashes"], expected["prompt_hashes"])
        self.assertEqual(report["cross_split_leakage"]["ids"], [])
        self.assertEqual(report["exit_code"], 1)


class ExportLeakageFuzzTests(unittest.TestCase):
    UNSEEN = [
        "Quantum lanterns orbit violet harbor surveillance engines daily.",
        "Velvet telescopes photograph amber canyon fossils remotely at dawn.",
        "Granite aqueducts channel silver mineral springs toward desert gardens.",
    ]

    def _expected_leaked(self, instruction):
        normalized = _norm(instruction)
        tris = _trigrams(instruction)
        return any(normalized == _norm(u) or _jaccard(tris, _trigrams(u)) >= 0.70
                   for u in self.UNSEEN)

    def test_randomized_export_pipeline_counts_and_survivors(self):
        rng = random.Random(SEED + 10)
        records = []
        for i in range(5):
            records.append({"id": "keep-%d" % i, "split": "train", "pack": "alpha-pack",
                            "prompt": _unique_prompt(rng, "keep%d" % i),
                            "response": "Answer %d with evidence." % i,
                            "oracle_outcome": True, "source_hash": "a" * 64})
        leak_ids = []
        for i, unseen in enumerate(self.UNSEEN):
            variants = [unseen.upper(), "  " + unseen.replace(" ", "   ") + "\t",
                        unseen[:-1] + "x"]
            prompt = variants[i % len(variants)]
            self.assertTrue(self._expected_leaked(prompt), prompt)
            rec = {"id": "leak-%d" % i, "split": "train", "prompt": prompt,
                   "response": "Leaked answer.", "oracle_outcome": True}
            leak_ids.append(rec["id"])
            records.append(rec)
        # Substring superset under threshold: kept, pinned semantics.
        superset = ("Please explain this carefully: " + self.UNSEEN[0]
                    + " Then discuss harbor crane semaphore queues, lunar greenhouse "
                      "irrigation cycles, and amber canyon geology at length.")
        self.assertFalse(self._expected_leaked(superset))
        self.assertLess(_jaccard(_trigrams(superset), _trigrams(self.UNSEEN[0])), 0.70)
        records.append({"id": "superset", "split": "train", "prompt": superset,
                        "response": "Superset answer.", "oracle_outcome": True})
        # A held-out answer still leaks when the instruction itself is novel.
        leak_ids.append("resp-only")
        records.append({"id": "resp-only", "split": "train",
                        "prompt": "Harbor crane semaphore briefing for dawn lifts today.",
                        "response": "Note: " + self.UNSEEN[1],
                        "oracle_outcome": True})
        # Failing oracle with leaked prompt: dropped (oracle gate first).
        records.append({"id": "fail-leak", "split": "train", "prompt": self.UNSEEN[2],
                        "response": "Wrong answer.", "oracle_outcome": False})
        # No usable response: dropped.
        records.append({"id": "no-resp", "split": "train",
                        "prompt": "Lunar greenhouse irrigation cycles explained clearly.",
                        "oracle_outcome": True})
        # Duplicate instruction+response pair: canonical-smaller wins.
        dup_b = {"id": "dup-b", "split": "train", "prompt": "Granite aqueduct maintenance schedule weekly.",
                 "response": "Same answer body.", "oracle_outcome": True, "source_hash": "b" * 64}
        dup_a = dict(dup_b, id="dup-a", source_hash="a" * 64)
        records.extend([dup_b, dup_a])
        winner = "dup-a" if _canon(dup_a) < _canon(dup_b) else "dup-b"
        expected_survivors = {"keep-%d" % i for i in range(5)} | {"superset", winner}
        rows, stats = EXPORT.convert_records(records, self.UNSEEN, seed=42)
        self.assertEqual(stats, {"in": len(records), "dropped": 2, "leaked": 4,
                                 "deduped": 1, "out": len(expected_survivors)})
        self.assertEqual(stats["in"], stats["dropped"] + stats["leaked"] + stats["deduped"] + stats["out"])
        self.assertEqual({r["id"] for r in rows}, expected_survivors)
        for row in rows:
            self.assertNotIn(row["id"], leak_ids)
            payload = _norm(row["messages"][1]["content"]) + "\x00" + _norm(row["messages"][2]["content"])
            self.assertEqual(row["dedup_hash"], hashlib.sha256(payload.encode("utf-8")).hexdigest())
        # Input order must not change survivors, stats, or seeded output order.
        shuffled = list(records)
        random.Random(SEED + 11).shuffle(shuffled)
        rows2, stats2 = EXPORT.convert_records(shuffled, self.UNSEEN, seed=42)
        self.assertEqual(stats2, stats)
        self.assertEqual(rows2, rows)

    def test_export_file_roundtrip_manifest_matches_independent_counts(self):
        rng = random.Random(SEED + 12)
        clean = {"id": "file-1", "split": "train", "pack": "alpha-pack",
                 "prompt": _unique_prompt(rng, "fileone"), "response": "File answer.",
                 "oracle_outcome": True}
        leaked = {"id": "file-2", "split": "train", "prompt": self.UNSEEN[0].upper(),
                  "response": "File leaked answer.", "oracle_outcome": True}
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            inp = _write_jsonl(base / "teacher.jsonl", [clean, leaked])
            unseen_path = _write_jsonl(base / "unseen.jsonl",
                                       [{"id": "u1", "prompt": p} for p in self.UNSEEN])
            out = base / "sft.jsonl"
            manifest = EXPORT.export_teacher_sft(inp, out, [unseen_path], seed=7)
            self.assertEqual((manifest["in"], manifest["dropped"], manifest["leaked"],
                              manifest["deduped"], manifest["out"]), (2, 0, 1, 0, 1))
            self.assertEqual(manifest["counts"], {"in": 2, "dropped": 0, "leaked": 1,
                                                  "deduped": 0, "out": 1})
            self.assertEqual(manifest["output_sha256"], _sha(out.read_text(encoding="utf-8")))
            self.assertNotIn(str(base), out.read_text(encoding="utf-8"))
            self.assertNotIn(str(base), (base / "sft.jsonl.stats.json").read_text(encoding="utf-8"))
            out_rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["id"] for r in out_rows], ["file-1"])

    def test_export_provenance_stripping_is_exact(self):
        row = {"id": 123, "pack": "   ", "split": " train ", "pack_slug": "evil-pack",
               "source_hash": "z" * 64, "trajectory_hash": "y" * 64,
               "prompt": "Harbor crane semaphore briefing for dawn lifts.",
               "response": "Briefing answer.", "oracle_outcome": True}
        with self.assertRaisesRegex(ValueError, "malformed provenance hash"):
            EXPORT.convert_records([row], [], seed=1)
        row["source_hash"] = _sha("src")
        row["trajectory_hash"] = _traj_hash(row)
        rows, stats = EXPORT.convert_records([row], [], seed=1)
        self.assertEqual(stats["out"], 1)
        # Only verbatim string split survives; non-string/blank id and pack
        # are stripped, and slug/hash metadata is never carried over.
        self.assertEqual(set(rows[0]), {"messages", "dedup_hash", "split"})
        self.assertEqual(rows[0]["split"], " train ")


class BuilderV2LeakageFuzzTests(unittest.TestCase):
    CLEAN_LAYERS = {
        "00-persona": "# Persona\n\nAct as the harbor crane specialist.\n",
        "01-rules": "# Rules\n\n- Never exceed the semaphore limit.\n- Log every lift.\n",
    }

    def _make_pack(self, root, slug, dev, unseen, receipt_ids, layers=None, manifest=None):
        pack = pathlib.Path(root) / slug
        (pack / "bench").mkdir(parents=True, exist_ok=True)
        (pack / "manifest.json").write_text(
            json.dumps({"slug": slug} if manifest is None else manifest), encoding="utf-8")
        _write_jsonl(pack / "bench" / "dev.jsonl", dev)
        _write_jsonl(pack / "bench" / "unseen.jsonl", unseen)
        (pack / "EVAL-RECEIPT-dev.json").write_text(json.dumps(
            {"adapted": {"results": [{"id": i, "passed": True} for i in receipt_ids]}}),
            encoding="utf-8")
        for stem, body in (self.CLEAN_LAYERS if layers is None else layers).items():
            layer_path = pack / "layers" / (stem + ".md")
            layer_path.parent.mkdir(parents=True, exist_ok=True)
            layer_path.write_text(body, encoding="utf-8")
        return pack

    def _bench(self, row_id, prompt, spec=None):
        return {"id": row_id, "prompt": prompt, "oracle_kind": "python_exec",
                "oracle_spec": {} if spec is None else spec}

    def test_randomized_fence_blocked_set_recomputed_independently(self):
        rng = random.Random(SEED + 20)
        unseen = [self._bench("u%d" % i, _unique_prompt(rng, "unseen%d" % i)) for i in range(4)]
        unseen_norms = [_norm(r["prompt"]) for r in unseen]
        dev = []
        clean_ids = []
        for i in range(3):
            clean_ids.append("c%d" % i)
            dev.append(self._bench("c%d" % i, _unique_prompt(rng, "clean%d" % i)))
        transforms = [
            lambda p: p.upper(),
            lambda p: "\t " + p.replace(" ", "   ") + "  ",
            lambda p: p[:-1] + "x",
            lambda p: p,
        ]
        mutant_ids = []
        for i, record in enumerate(unseen):
            mutant_ids.append("m%d" % i)
            dev.append(self._bench("m%d" % i, transforms[i % len(transforms)](record["prompt"])))
        # Clean prompt, but oracle_spec (hence assistant) contains unseen text.
        dev.append(self._bench("spec-leak", _unique_prompt(rng, "speclean"),
                               spec={"note": unseen[0]["prompt"]}))
        layers = dict(self.CLEAN_LAYERS)
        layers["02-leaky"] = "# Leaky\n\n" + unseen[1]["prompt"] + "\n"
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "root"
            self._make_pack(root, "alpha-pack", dev, unseen,
                            [r["id"] for r in dev], layers=layers)
            # Independent expected blocked set for dev rows.
            expected_blocked = set()
            for record in dev:
                tris = _trigrams(record["prompt"])
                exact = _norm(record["prompt"]) in unseen_norms
                near = any(_jaccard(tris, _trigrams(u)) >= 0.70 for u in unseen_norms)
                assistant_text = _canon(record.get("oracle_spec", {}))
                contained = any(n and n in _norm(assistant_text) for n in unseen_norms)
                if exact or near or contained:
                    expected_blocked.add(record["id"])
            self.assertEqual(expected_blocked, set(mutant_ids) | {"spec-leak"})
            trajectories, stats = V2.build_corpus(root)
            # Plus the leaky layer trajectory.
            self.assertEqual(stats["leaked_blocked"], len(expected_blocked) + 1)
            emitted_dev = {t["record_id"] for t in trajectories if t["kind"] == "dev_task"}
            self.assertEqual(emitted_dev, set(clean_ids))
            emitted_layers = {t["record_id"] for t in trajectories if t["kind"] == "layer_rule"}
            self.assertEqual(emitted_layers, {"00-persona", "01-rules"})
            # No unseen id, prompt, or record hash anywhere in emitted rows.
            unseen_hashes = {_prompt_hash(r["prompt"]) for r in unseen}
            unseen_source = {_sha(_canon(r)) for r in unseen}
            # Pack context is over all layers on disk, including the leaky one.
            all_layers = dict(self.CLEAN_LAYERS)
            all_layers["02-leaky"] = layers["02-leaky"]
            context_pairs = [[stem, _sha(body.strip())]
                             for stem, body in sorted(all_layers.items())]
            expected_context = _sha(_canon(context_pairs))
            for row in trajectories:
                self.assertEqual(row["split"], "dev")
                self.assertEqual(row["pack"], "alpha-pack")
                self.assertEqual(row["pack_slug"], "alpha-pack")
                self.assertEqual(row["id"], row["trajectory_id"])
                self.assertEqual(row["trajectory_hash"], _traj_hash(row))
                self.assertEqual(row["pack_context_hash"], expected_context)
                self.assertNotIn(_norm(row["prompt"]), unseen_norms)
                self.assertNotIn(_prompt_hash(row["prompt"]), unseen_hashes)
                self.assertNotIn(row["source_hash"], unseen_source)
                self.assertNotIn(row["record_id"], {r["id"] for r in unseen})

    def test_unseen_id_reuse_with_distinct_prompt_is_prompt_fence_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "root"
            unseen = [self._bench("u1", "Quantum lanterns orbit violet harbor surveillance engines.")]
            dev = [self._bench("u1", "Crane safety briefing about harbor lifts at dawn today.")]
            self._make_pack(root, "alpha-pack", dev, unseen, ["u1"])
            trajectories, stats = V2.build_corpus(root)
            self.assertEqual(stats["leaked_blocked"], 0)
            self.assertIn("alpha-pack__dev__u1", {t["trajectory_id"] for t in trajectories})

    def test_mutated_manifest_slug_rejected_and_missing_slug_falls_back(self):
        dev = [self._bench("d1", "Clean prompt about harbor cranes today.")]
        unseen = [self._bench("u1", "Quantum lanterns orbit violet harbor surveillance engines.")]
        bad_manifests = [
            {"slug": "evil-pack"},
            {"slug": "Alpha-pack"},
            {"slug": "alpha-pack "},
            {"slug": ""},
            {"slug": 123},
            {"slug": None},
        ]
        for manifest in bad_manifests:
            with tempfile.TemporaryDirectory() as td:
                root = pathlib.Path(td) / "root"
                self._make_pack(root, "alpha-pack", dev, unseen, ["d1"], manifest=manifest)
                with self.assertRaises(ValueError) as ctx:
                    V2.build_corpus(root)
                self.assertIn("slug", str(ctx.exception), manifest)
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "root"
            self._make_pack(root, "alpha-pack", dev, unseen, ["d1"], manifest={"other": 1})
            trajectories, _stats = V2.build_corpus(root)
            self.assertTrue(trajectories)
            self.assertEqual({t["pack_slug"] for t in trajectories}, {"alpha-pack"})
            for row in trajectories:
                self.assertEqual(row["trajectory_hash"], _traj_hash(row))

    def test_layer_body_mutation_changes_context_and_source_hashes(self):
        dev = [self._bench("d1", "Clean prompt about harbor cranes today.")]
        unseen = [self._bench("u1", "Quantum lanterns orbit violet harbor surveillance engines.")]
        hashes_by_variant = []
        for body_suffix in ("calm.", "stormy."):
            layers = {"00-a": "# A\n\nHarbor crane rules are %s\n" % body_suffix}
            with tempfile.TemporaryDirectory() as td:
                root = pathlib.Path(td) / "root"
                self._make_pack(root, "alpha-pack", dev, unseen, ["d1"], layers=layers)
                trajectories, _stats = V2.build_corpus(root)
                layer_row = next(t for t in trajectories if t["kind"] == "layer_rule")
                self.assertEqual(layer_row["source_hash"], _sha(layers["00-a"].strip()))
                self.assertEqual(
                    layer_row["pack_context_hash"],
                    _sha(_canon([["00-a", _sha(layers["00-a"].strip())]])))
                self.assertEqual(layer_row["trajectory_hash"], _traj_hash(layer_row))
                hashes_by_variant.append(
                    (layer_row["source_hash"], layer_row["pack_context_hash"],
                     layer_row["trajectory_hash"]))
        self.assertNotEqual(hashes_by_variant[0], hashes_by_variant[1])
        # Tampering with slug/context after the fact breaks the hash binding.
        tampered = dict(layer_row)
        tampered["pack_slug"] = "evil-pack"
        self.assertNotEqual(tampered["trajectory_hash"], _traj_hash(tampered))


if __name__ == "__main__":
    unittest.main()
