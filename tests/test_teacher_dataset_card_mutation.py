"""Mutation-killer tests for sidora/build_teacher_dataset_card.py.

Stdlib unittest only, hermetic TemporaryDirectory fixtures. Every
expected trajectory hash, canonical corpus hash, count, and rendered
card byte string below is recomputed independently with hashlib and
json (never via the module under test helpers), so flipping an
operator, swapping a variable, dropping a clause, or changing a
constant in the builder turns at least one exact assertion red.

Mutant classes targeted that can escape the accepted card tests:
per-pack/per-split counter swaps and off-by-one counts, pack_slug
versus pack priority, trajectory_id versus id priority, declared
hash/count key priority in manifests and receipts, bool/float count
acceptance, sibling stats auto-discovery precedence, stale
trajectory hashes after split/pack/prompt tampering, uppercase or
padded declared hashes, receipt count/file validation, unseen-split
case handling and record_id priority, and byte-level --check.
"""

import hashlib
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "sidora" / "build_teacher_dataset_card.py"
CORPUS_NAME = "teacher_corpus_v2.jsonl"


def _load_module():
    spec = importlib.util.spec_from_file_location("build_teacher_dataset_card", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CARD = _load_module()


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _identity(row):
    for key in ("trajectory_id", "id"):
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _traj_hash(row):
    payload = {k: v for k, v in row.items() if k != "trajectory_hash"}
    return hashlib.sha256(_canon(payload).encode("utf-8")).hexdigest()


def _corpus_sha(rows):
    ordered = sorted(rows, key=lambda r: (_identity(r), _canon(r)))
    data = "".join(_canon(r) + "\n" for r in ordered).encode("utf-8")
    return _sha_bytes(data), data


def make_row(row_id, pack, split, prompt, *, with_hash=True, extra=None, omit=()):
    row = {
        "id": row_id,
        "trajectory_id": row_id,
        "pack": pack,
        "pack_slug": pack,
        "split": split,
        "kind": "dev_task",
        "record_id": row_id,
        "prompt": prompt,
        "oracle_outcome": "passed",
        "source_hash": hashlib.sha256(("source:" + row_id).encode("utf-8")).hexdigest(),
    }
    if extra:
        row.update(extra)
    for key in omit:
        row.pop(key, None)
    if with_hash:
        row["trajectory_hash"] = _traj_hash(row)
    return row


def retag(row, **changes):
    clone = dict(row)
    clone.pop("trajectory_hash", None)
    clone.update(changes)
    clone["trajectory_hash"] = _traj_hash(clone)
    return clone


def fixture_rows():
    # Insertion order is deliberately not sorted order, and every
    # count is asymmetric: packs zeta 5 / alpha 2, splits train 4 /
    # dev 2 / test 1, total 7. One prompt carries non-ASCII text so
    # ensure_ascii mutants change the canonical hashes.
    specs = [
        ("m-train-3", "zeta-pack", "train", "Violet harbor lanterns over cedar piers."),
        ("a-dev-1", "alpha-pack", "dev", "Cafe semaphore queues at dawn with lambda signals."),
        ("m-train-1", "zeta-pack", "train", "Lunar irrigation cycles for terraced orchards."),
        ("a-test-1", "alpha-pack", "test", "Amber canyon fossils photographed remotely."),
        ("m-dev-1", "zeta-pack", "dev", "Quantum lanterns orbit harbor surveillance engines."),
        ("m-train-4", "zeta-pack", "train", "Velvet telescopes photograph amber canyon fossils."),
        ("m-train-2", "zeta-pack", "train", "Singular vectors over finite fields in practice."),
    ]
    rows = [make_row(*s) for s in specs]
    rows[1] = retag(rows[1], prompt="Café semaphore queues at dawn λ signals.")
    return rows


def write_jsonl(path, rows, reverse_keys=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for row in rows:
        if reverse_keys:
            items = list(row.items())
            items.reverse()
            lines.append(json.dumps(dict(items), ensure_ascii=False))
        else:
            lines.append(json.dumps(row, ensure_ascii=False, sort_keys=True))
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return path


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path


def manifest_obj(corpus_path, rows, *, sha=None, counts_out=7, counts_in=7,
                 top_out=7, output_file=None, extra_top=None, extra_counts=None):
    obj = {
        "counts": {"in": counts_in, "dropped": 0, "leaked": 0, "deduped": 0, "out": counts_out},
        "out": top_out,
        "output_file": output_file if output_file is not None else corpus_path.name,
        "output_sha256": sha if sha is not None else _sha_bytes(corpus_path.read_bytes()),
        "seed": 42,
    }
    if extra_top:
        obj.update(extra_top)
    if extra_counts:
        obj["counts"].update(extra_counts)
    return obj


class MutationBase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.base = pathlib.Path(self._td.name)

    def corpus(self, rows, name=CORPUS_NAME, sub=""):
        return write_jsonl(self.base / sub / name, rows)

    def build(self, rows, *, sub="", corpus_name=CORPUS_NAME):
        path = self.corpus(rows, name=corpus_name, sub=sub)
        return CARD.build_card(path), path

    def build_with_sidecar(self, rows, obj, *, kind="manifest", sub=""):
        path = self.corpus(rows, sub=sub)
        side = write_json(self.base / sub / ("sidecar-%s.json" % kind), obj)
        kw = {"manifest_path": side} if kind == "manifest" else {"receipt_path": side}
        return CARD.build_card(path, **kw), path, side


class IndependentHashTests(MutationBase):
    def test_corpus_sha256_matches_independent_canonical_hash(self):
        rows = fixture_rows()
        card, _path = self.build(rows)
        expected_sha, expected_bytes = _corpus_sha(rows)
        self.assertEqual(card["corpus_sha256"], expected_sha)
        self.assertEqual(len(expected_sha), 64)
        self.assertEqual(CARD.canonical_corpus_bytes(rows), expected_bytes)
        self.assertEqual(CARD.corpus_sha256(list(reversed(rows))), expected_sha)
        # Canonical lines are ordered by identity, not input order.
        lines = expected_bytes.decode("utf-8").splitlines()
        identities = [json.loads(line)["id"] for line in lines]
        self.assertEqual(
            identities,
            ["a-dev-1", "a-test-1", "m-dev-1", "m-train-1", "m-train-2", "m-train-3", "m-train-4"],
        )

    def test_trajectory_hash_excludes_itself_and_key_order(self):
        row = fixture_rows()[0]
        expected = _traj_hash(row)
        self.assertEqual(row["trajectory_hash"], expected)
        self.assertEqual(CARD.compute_trajectory_hash(dict(row, trajectory_hash="0" * 64)), expected)
        self.assertEqual(CARD.compute_trajectory_hash(dict(reversed(list(row.items())))), expected)

    def test_prompt_change_with_fresh_hash_changes_sha_not_counts(self):
        rows = fixture_rows()
        changed = list(rows)
        changed[0] = retag(rows[0], prompt="Harbor lanterns moved to a violet cedar pier.")
        card_base, _ = self.build(rows, sub="base")
        card_changed, _ = self.build(changed, sub="changed")
        self.assertEqual(card_changed["corpus_sha256"], _corpus_sha(changed)[0])
        self.assertNotEqual(card_changed["corpus_sha256"], card_base["corpus_sha256"])
        self.assertEqual(card_changed["total_records"], 7)
        self.assertEqual(card_changed["per_pack"], {"alpha-pack": 2, "zeta-pack": 5})
        self.assertEqual(card_changed["per_split"], {"dev": 2, "test": 1, "train": 4})

    def test_reorder_and_key_reversal_produce_identical_card_bytes(self):
        rows = fixture_rows()
        card_a, _ = self.build(rows, sub="a")
        path_b = write_jsonl(self.base / "b" / CORPUS_NAME, list(reversed(rows)), reverse_keys=True)
        card_b = CARD.build_card(path_b)
        self.assertEqual(card_a, card_b)
        self.assertEqual(CARD.render_card(card_a), CARD.render_card(card_b))
        expected_bytes = (json.dumps(card_a, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        self.assertEqual(CARD.render_card(card_a), expected_bytes)
        # Top-level keys appear in sorted order in the rendered bytes.
        text = expected_bytes.decode("utf-8")
        positions = [text.index('"%s"' % key) for key in sorted(card_a)]
        self.assertEqual(positions, sorted(positions))


class ExactAccountingTests(MutationBase):
    def test_exact_counts_and_sorted_key_order(self):
        card, _ = self.build(fixture_rows())
        self.assertEqual(card["total_records"], 7)
        self.assertEqual(card["per_pack"], {"alpha-pack": 2, "zeta-pack": 5})
        self.assertEqual(card["per_split"], {"dev": 2, "test": 1, "train": 4})
        self.assertEqual(list(card["per_pack"].keys()), ["alpha-pack", "zeta-pack"])
        self.assertEqual(list(card["per_split"].keys()), ["dev", "test", "train"])
        self.assertEqual(card["teacher_incoda_slugs"], ["alpha-pack", "zeta-pack"])
        self.assertEqual(sum(card["per_pack"].values()), 7)
        self.assertEqual(sum(card["per_split"].values()), 7)
        self.assertEqual(card["excluded_unseen_ids"], [])
        self.assertEqual(card["excluded_unseen_count"], 0)

    def test_single_record_boundary(self):
        row = make_row("only-1", "solo-pack", "dev", "A lone trajectory worth counting exactly.")
        card, _ = self.build([row])
        expected_sha, _data = _corpus_sha([row])
        self.assertEqual(card["total_records"], 1)
        self.assertEqual(card["per_pack"], {"solo-pack": 1})
        self.assertEqual(card["per_split"], {"dev": 1})
        self.assertEqual(card["teacher_incoda_slugs"], ["solo-pack"])
        self.assertEqual(card["corpus_sha256"], expected_sha)

    def test_relabel_one_row_split_changes_only_split_counts(self):
        rows = fixture_rows()
        changed = list(rows)
        changed[1] = retag(rows[1], split="train")  # a-dev-1: dev -> train
        card, _ = self.build(changed)
        self.assertEqual(card["per_split"], {"dev": 1, "test": 1, "train": 5})
        self.assertEqual(card["per_pack"], {"alpha-pack": 2, "zeta-pack": 5})
        self.assertEqual(card["total_records"], 7)
        self.assertEqual(card["corpus_sha256"], _corpus_sha(changed)[0])

    def test_swap_split_labels_between_rows_changes_sha_not_counts(self):
        rows = fixture_rows()
        changed = list(rows)
        changed[1] = retag(rows[1], split="train")
        changed[2] = retag(rows[2], split="dev")
        card, _ = self.build(changed)
        self.assertEqual(card["per_split"], {"dev": 2, "test": 1, "train": 4})
        self.assertNotEqual(card["corpus_sha256"], _corpus_sha(rows)[0])
        self.assertEqual(card["corpus_sha256"], _corpus_sha(changed)[0])

    def test_relabel_pack_changes_pack_counts_and_slugs(self):
        rows = fixture_rows()
        changed = [retag(r, pack="zeta-pack", pack_slug="zeta-pack") if r["pack_slug"] == "alpha-pack" else r for r in rows]
        card, _ = self.build(changed)
        self.assertEqual(card["per_pack"], {"zeta-pack": 7})
        self.assertEqual(card["teacher_incoda_slugs"], ["zeta-pack"])
        self.assertEqual(card["per_split"], {"dev": 2, "test": 1, "train": 4})
        self.assertEqual(card["corpus_sha256"], _corpus_sha(changed)[0])

    def test_pack_slug_wins_over_pack_and_empty_falls_back(self):
        rows = [
            make_row("p-1", "alpha-pack", "dev", "Pack slug must win over decoy pack.", extra={"pack": "decoy-pack"}),
            make_row("p-2", "beta-pack", "dev", "Empty pack slug falls back to pack.", extra={"pack_slug": ""}),
            make_row("p-3", "beta-pack", "train", "Missing pack slug falls back to pack.", omit=("pack_slug",)),
            make_row("p-4", "beta-pack", "train", "None pack slug falls back to pack.", extra={"pack_slug": None}),
        ]
        card, _ = self.build(rows)
        self.assertEqual(card["per_pack"], {"alpha-pack": 1, "beta-pack": 3})
        self.assertEqual(card["teacher_incoda_slugs"], ["alpha-pack", "beta-pack"])
        self.assertEqual(card["per_split"], {"dev": 2, "train": 2})
        self.assertEqual(card["corpus_sha256"], _corpus_sha(rows)[0])

    def test_padded_pack_and_split_are_stripped_in_counts(self):
        rows = [
            make_row("pad-1", " alpha-pack ", " dev ", "Padded labels hash over raw values."),
            make_row("pad-2", "alpha-pack", "dev", "Unpadded twin shares the stripped labels."),
        ]
        card, _ = self.build(rows)
        self.assertEqual(card["per_pack"], {"alpha-pack": 2})
        self.assertEqual(card["per_split"], {"dev": 2})
        self.assertEqual(card["teacher_incoda_slugs"], ["alpha-pack"])
        self.assertEqual(card["corpus_sha256"], _corpus_sha(rows)[0])


class DuplicateIdentityTests(MutationBase):
    def _expect_value_error(self, rows, needle):
        path = self.corpus(rows)
        with self.assertRaises(ValueError) as ctx:
            CARD.build_card(path)
        self.assertIn(needle, str(ctx.exception))

    def test_duplicate_trajectory_id_with_fresh_hashes_rejected(self):
        rows = fixture_rows()
        impostor = make_row("m-train-3", "zeta-pack", "train", "A different prompt reusing the identity.")
        self._expect_value_error(rows + [impostor], "duplicate")

    def test_trajectory_id_wins_over_id_for_duplicates(self):
        a = make_row("id-a", "alpha-pack", "dev", "First row with shared trajectory identity.", extra={"trajectory_id": "shared-traj"})
        b = make_row("id-b", "alpha-pack", "dev", "Second row reusing trajectory identity.", extra={"trajectory_id": "shared-traj"})
        self._expect_value_error([a, b], "duplicate")

    def test_blank_trajectory_id_falls_back_to_id_for_duplicates(self):
        a = make_row("shared-id", "alpha-pack", "dev", "Blank trajectory id, real id present.", extra={"trajectory_id": "   "})
        b = make_row("shared-id", "alpha-pack", "train", "Missing trajectory id reuses the id.", omit=("trajectory_id",))
        self._expect_value_error([a, b], "duplicate")

    def test_case_distinct_identities_are_not_duplicates(self):
        rows = [
            make_row("Dup-1", "alpha-pack", "dev", "Uppercase identity is a distinct row."),
            make_row("dup-1", "alpha-pack", "dev", "Lowercase identity is a distinct row."),
        ]
        card, _ = self.build(rows)
        self.assertEqual(card["total_records"], 2)
        self.assertEqual(card["per_pack"], {"alpha-pack": 2})
        self.assertEqual(card["per_split"], {"dev": 2})

    def test_missing_identity_rejected(self):
        row = make_row("ghost", "alpha-pack", "dev", "No usable identity on this row.", extra={"trajectory_id": " ", "id": ""})
        self._expect_value_error([row], "missing a trajectory_id")


class TamperRejectionTests(MutationBase):
    def _expect_reject(self, rows, needle, sub=""):
        path = self.corpus(rows, sub=sub)
        with self.assertRaises(ValueError) as ctx:
            CARD.build_card(path)
        self.assertIn(needle, str(ctx.exception))
        return path

    def test_tampered_prompt_with_stale_hash_rejected(self):
        rows = fixture_rows()
        rows[3] = dict(rows[3], prompt="Amber canyon fossils were never photographed.")
        self._expect_reject(rows, "trajectory_hash mismatch")

    def test_swapped_split_label_with_stale_hash_rejected(self):
        rows = fixture_rows()
        rows[1] = dict(rows[1], split="train")
        self._expect_reject(rows, "trajectory_hash mismatch")

    def test_swapped_pack_label_with_stale_hash_rejected(self):
        rows = fixture_rows()
        rows[1] = dict(rows[1], pack="zeta-pack", pack_slug="zeta-pack")
        self._expect_reject(rows, "trajectory_hash mismatch")

    def test_reordered_rows_with_one_stale_hash_rejected(self):
        rows = list(reversed(fixture_rows()))
        rows[2] = dict(rows[2], prompt="Reordered and tampered without a fresh hash.")
        self._expect_reject(rows, "trajectory_hash mismatch")

    def test_uppercase_trajectory_hash_rejected(self):
        row = None
        for i in range(200):
            candidate = make_row("case-%d" % i, "alpha-pack", "dev", "Hash case probe number %d." % i, with_hash=False)
            digest = _traj_hash(candidate)
            if any(ch.isalpha() for ch in digest):
                candidate["trajectory_hash"] = digest.upper()
                row = candidate
                break
        self.assertIsNotNone(row)
        self._expect_reject([row], "not a lowercase")

    def test_malformed_trajectory_hash_shapes_rejected(self):
        good = make_row("shape-1", "alpha-pack", "dev", "Digest shape probe with exact text.")
        digest = good["trajectory_hash"]
        bad_values = [digest[:63], digest + "a", "g" * 64, "z" + digest[1:], 12345, ["x"]]
        for bad in bad_values:
            with self.subTest(bad=repr(bad)):
                row = make_row("shape-1", "alpha-pack", "dev", "Digest shape probe with exact text.", with_hash=False)
                row["trajectory_hash"] = bad
                self._expect_reject([row], "trajectory_hash")


class ManifestMutationTests(MutationBase):
    def test_manifest_count_boundary_triplet_around_seven(self):
        rows = fixture_rows()
        for declared, accepted in ((6, False), (7, True), (8, False), (0, False), (70, False)):
            with self.subTest(declared=declared):
                path = self.corpus(rows, sub="c%d" % declared)
                obj = manifest_obj(path, rows, counts_out=declared, counts_in=declared, top_out=declared)
                side = write_json(self.base / ("c%d" % declared) / "stats.json", obj)
                if accepted:
                    card = CARD.build_card(path, manifest_path=side)
                    self.assertEqual(card["total_records"], 7)
                    self.assertEqual(card["manifest"]["sha256"], _sha_bytes(path.read_bytes()))
                else:
                    with self.assertRaises(ValueError) as ctx:
                        CARD.build_card(path, manifest_path=side)
                    self.assertIn("count mismatch", str(ctx.exception))

    def test_manifest_count_priority_counts_out_wins(self):
        rows = fixture_rows()
        path = self.corpus(rows, sub="accept")
        obj = manifest_obj(path, rows, counts_out=7, counts_in=999, top_out=999,
                           extra_counts={"total_records": 999, "trajectories": 999, "records": 999})
        side = write_json(self.base / "accept" / "stats.json", obj)
        card = CARD.build_card(path, manifest_path=side)
        self.assertEqual(card["total_records"], 7)

        path2 = self.corpus(rows, sub="reject")
        obj2 = manifest_obj(path2, rows, counts_out=999, counts_in=7, top_out=7,
                            extra_counts={"total_records": 7, "trajectories": 7, "records": 7})
        side2 = write_json(self.base / "reject" / "stats.json", obj2)
        with self.assertRaises(ValueError) as ctx:
            CARD.build_card(path2, manifest_path=side2)
        self.assertIn("count mismatch", str(ctx.exception))

    def test_manifest_non_integer_counts_rejected(self):
        rows = fixture_rows()
        for bad in (True, 7.0, "7"):
            with self.subTest(bad=repr(bad)):
                sub = "bad-%s" % type(bad).__name__
                path = self.corpus(rows, sub=sub)
                obj = manifest_obj(path, rows, counts_out=bad, top_out=bad)
                side = write_json(self.base / sub / "stats.json", obj)
                with self.assertRaises(ValueError) as ctx:
                    CARD.build_card(path, manifest_path=side)
                self.assertIn("non-integer", str(ctx.exception))

    def test_manifest_hash_first_and_last_char_tamper_rejected(self):
        rows = fixture_rows()
        raw = None
        base_path = self.corpus(rows, sub="probe")
        raw = _sha_bytes(base_path.read_bytes())
        flipped_first = ("0" if raw[0] != "0" else "1") + raw[1:]
        flipped_last = raw[:-1] + ("0" if raw[-1] != "0" else "1")
        for label, bad in (("first", flipped_first), ("last", flipped_last), ("short", raw[:63]), ("nonhex", "g" * 64), ("int", 12345)):
            with self.subTest(label=label):
                sub = "tamper-" + label
                path = self.corpus(rows, sub=sub)
                obj = manifest_obj(path, rows, sha=bad)
                side = write_json(self.base / sub / "stats.json", obj)
                with self.assertRaises(ValueError) as ctx:
                    CARD.build_card(path, manifest_path=side)
                self.assertTrue(
                    "hash mismatch" in str(ctx.exception)
                    or "malformed sha256" in str(ctx.exception),
                    str(ctx.exception),
                )

    def test_manifest_hash_priority_output_sha256_wins(self):
        rows = fixture_rows()
        path = self.corpus(rows, sub="accept")
        raw = _sha_bytes(path.read_bytes())
        obj = manifest_obj(path, rows, sha=raw,
                           extra_top={"corpus_sha256": "f" * 64, "sha256": "e" * 64, "corpus_hash": "d" * 64})
        side = write_json(self.base / "accept" / "stats.json", obj)
        card = CARD.build_card(path, manifest_path=side)
        self.assertEqual(card["manifest"]["sha256"], raw)

        path2 = self.corpus(rows, sub="reject")
        obj2 = manifest_obj(path2, rows, sha="f" * 64,
                            extra_top={"corpus_sha256": _corpus_sha(rows)[0]})
        side2 = write_json(self.base / "reject" / "stats.json", obj2)
        with self.assertRaises(ValueError) as ctx:
            CARD.build_card(path2, manifest_path=side2)
        self.assertIn("hash mismatch", str(ctx.exception))

    def test_manifest_uppercase_padded_hash_accepted_and_normalized(self):
        rows = fixture_rows()
        path = self.corpus(rows, sub="upper")
        raw = _sha_bytes(path.read_bytes())
        obj = manifest_obj(path, rows, sha="  " + raw.upper() + " ")
        side = write_json(self.base / "upper" / "stats.json", obj)
        card = CARD.build_card(path, manifest_path=side)
        self.assertEqual(card["manifest"]["sha256"], raw)
        self.assertEqual(card["manifest"]["file"], "stats.json")
        self.assertEqual(card["manifest"]["output_file"], CORPUS_NAME)
        self.assertTrue(card["manifest"]["present"])

    def test_manifest_accepts_raw_or_canonical_sha_for_reordered_file(self):
        rows = fixture_rows()
        canonical = _corpus_sha(rows)[0]
        for label, sha_of in (("raw", lambda p: _sha_bytes(p.read_bytes())), ("canonical", lambda p: canonical)):
            with self.subTest(label=label):
                path = self.corpus(list(reversed(rows)), sub=label)
                obj = manifest_obj(path, rows, sha=sha_of(path))
                side = write_json(self.base / label / "stats.json", obj)
                card = CARD.build_card(path, manifest_path=side)
                self.assertEqual(card["corpus_sha256"], canonical)
                self.assertEqual(card["manifest"]["sha256"], sha_of(path))

    def test_manifest_output_file_priority_and_basename_normalization(self):
        rows = fixture_rows()
        path = self.corpus(rows, sub="accept")
        obj = manifest_obj(path, rows, output_file="/deep/somewhere/" + CORPUS_NAME,
                           extra_top={"corpus_file": "wrong-name.jsonl"})
        side = write_json(self.base / "accept" / "stats.json", obj)
        card = CARD.build_card(path, manifest_path=side)
        self.assertEqual(card["manifest"]["output_file"], CORPUS_NAME)

        path2 = self.corpus(rows, sub="reject")
        obj2 = manifest_obj(path2, rows, output_file="other.jsonl",
                            extra_top={"corpus_file": CORPUS_NAME})
        side2 = write_json(self.base / "reject" / "stats.json", obj2)
        with self.assertRaises(ValueError) as ctx:
            CARD.build_card(path2, manifest_path=side2)
        self.assertIn("other.jsonl", str(ctx.exception))

    def test_sibling_stats_auto_discovered_and_tamper_fails_closed(self):
        rows = fixture_rows()
        path = self.corpus(rows, sub="bad-sibling")
        write_json(self.base / "bad-sibling" / (CORPUS_NAME + ".stats.json"),
                   manifest_obj(path, rows, counts_out=8, top_out=8))
        with self.assertRaises(ValueError) as ctx:
            CARD.build_card(path)
        self.assertIn("count mismatch", str(ctx.exception))

        path2 = self.corpus(rows, sub="good-sibling")
        write_json(self.base / "good-sibling" / (CORPUS_NAME + ".stats.json"),
                   manifest_obj(path2, rows, sha=_corpus_sha(rows)[0]))
        card = CARD.build_card(path2)
        self.assertEqual(card["manifest"]["file"], CORPUS_NAME + ".stats.json")
        self.assertEqual(card["manifest"]["sha256"], _corpus_sha(rows)[0])

    def test_explicit_manifest_or_receipt_suppresses_broken_sibling(self):
        rows = fixture_rows()
        path = self.corpus(rows, sub="suppress")
        write_json(self.base / "suppress" / (CORPUS_NAME + ".stats.json"),
                   manifest_obj(path, rows, counts_out=999, top_out=999))
        good = write_json(self.base / "suppress" / "explicit.json", manifest_obj(path, rows))
        card = CARD.build_card(path, manifest_path=good)
        self.assertEqual(card["manifest"]["file"], "explicit.json")

        receipt = write_json(self.base / "suppress" / "receipt.json",
                             {"corpus_sha256": _corpus_sha(rows)[0]})
        card2 = CARD.build_card(path, receipt_path=receipt)
        self.assertIsNone(card2["manifest"])
        self.assertEqual(card2["receipt"]["file"], "receipt.json")


class ReceiptMutationTests(MutationBase):
    def test_receipt_ignores_count_and_output_file_but_validates_hash(self):
        rows = fixture_rows()
        obj = {
            "corpus_sha256": _corpus_sha(rows)[0],
            "output_file": "some-other-corpus.jsonl",
            "counts": {"out": 999},
            "out": 999,
        }
        card, _path, _side = self.build_with_sidecar(rows, obj, kind="receipt")
        self.assertEqual(
            card["receipt"],
            {"file": "sidecar-receipt.json", "output_file": "some-other-corpus.jsonl",
             "present": True, "sha256": _corpus_sha(rows)[0]},
        )
        self.assertEqual(card["total_records"], 7)

    def test_receipt_hash_priority_sha256_over_corpus_hash(self):
        rows = fixture_rows()
        canonical = _corpus_sha(rows)[0]
        card, _p, _s = self.build_with_sidecar(
            rows, {"sha256": canonical, "corpus_hash": "f" * 64}, kind="receipt", sub="accept")
        self.assertEqual(card["receipt"]["sha256"], canonical)

        path = self.corpus(rows, sub="reject")
        side = write_json(self.base / "reject" / "r.json",
                          {"sha256": "f" * 64, "corpus_hash": canonical})
        with self.assertRaises(ValueError) as ctx:
            CARD.build_card(path, receipt_path=side)
        self.assertIn("hash mismatch", str(ctx.exception))

    def test_receipt_stale_hash_after_content_tamper_rejected(self):
        rows = fixture_rows()
        path = self.corpus(rows, sub="stale")
        side = write_json(self.base / "stale" / "r.json", {"corpus_sha256": "a" * 64})
        with self.assertRaises(ValueError) as ctx:
            CARD.build_card(path, receipt_path=side)
        self.assertIn("hash mismatch", str(ctx.exception))


class UnseenMutationTests(MutationBase):
    def test_unseen_ids_sorted_deduped_across_files_any_arg_order(self):
        rows = fixture_rows()
        path = self.corpus(rows)
        f1 = write_jsonl(self.base / "u1.jsonl", [{"id": "u9"}, {"id": "u1"}, {"id": "u1"}])
        f2 = write_jsonl(self.base / "u2.jsonl", [{"id": "u5"}, {"id": "u1"}])
        for order in ((f1, f2), (f2, f1)):
            card = CARD.build_card(path, unseen_paths=list(order))
            self.assertEqual(card["excluded_unseen_ids"], ["u1", "u5", "u9"])
            self.assertEqual(card["excluded_unseen_count"], 3)

    def test_unseen_split_case_insensitive_and_record_id_priority(self):
        rows = fixture_rows() + [
            make_row("traj-sealed-1", "alpha-pack", " UnSeEn ", "Sealed prompt must stay excluded.",
                     extra={"record_id": "rec-sealed"}),
        ]
        card, _ = self.build(rows)
        self.assertEqual(card["excluded_unseen_ids"], ["rec-sealed"])
        self.assertEqual(card["excluded_unseen_count"], 1)
        self.assertEqual(card["per_split"], {"UnSeEn": 1, "dev": 2, "test": 1, "train": 4})
        self.assertEqual(card["total_records"], 8)


class CheckCliMutationTests(MutationBase):
    def _run(self, args):
        return subprocess.run(
            [sys.executable, str(SCRIPT)] + [str(a) for a in args],
            capture_output=True, text=True, timeout=120, cwd=str(self.base),
        )

    def test_check_rejects_whitespace_and_digit_tampering(self):
        rows = fixture_rows()
        corpus = self.corpus(rows)
        out = self.base / "card.json"
        proc = self._run(["--input", corpus, "--out", out])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        pristine = out.read_bytes()

        ok = self._run(["--input", corpus, "--out", out, "--check"])
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(out.read_bytes(), pristine)

        # Whitespace-only tamper: JSON-parses identically, bytes differ.
        out.write_bytes(pristine + b" ")
        bad_ws = self._run(["--input", corpus, "--out", out, "--check"])
        self.assertNotEqual(bad_ws.returncode, 0)
        self.assertEqual(out.read_bytes(), pristine + b" ")

        # One-digit tamper of total_records: 7 -> 8.
        tampered = pristine.replace(b'"total_records": 7', b'"total_records": 8')
        self.assertNotEqual(tampered, pristine)
        out.write_bytes(tampered)
        bad_digit = self._run(["--input", corpus, "--out", out, "--check"])
        self.assertNotEqual(bad_digit.returncode, 0)
        self.assertEqual(out.read_bytes(), tampered)

        # One-hex-digit tamper of corpus_sha256 inside the card.
        card = json.loads(pristine.decode("utf-8"))
        sha = card["corpus_sha256"]
        flipped = ("0" if sha[0] != "0" else "1") + sha[1:]
        out.write_bytes(pristine.replace(sha.encode("utf-8"), flipped.encode("utf-8")))
        bad_sha = self._run(["--input", corpus, "--out", out, "--check"])
        self.assertNotEqual(bad_sha.returncode, 0)


if __name__ == "__main__":
    unittest.main()
