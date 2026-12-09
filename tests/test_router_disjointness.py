"""Property tests for Star Fleet Captain owned_paths disjointness.

Contract pinned from incoda-router (layers/01-rules.md rule 2 and 3,
layers/03-tools-scripts.md pre-flight self-check, bench/dev.jsonl
router-dev-01):

- Strict pairwise disjointness: no two workers in one wave may share a
  file path, and no owned path may equal or be a directory (segment)
  prefix of a path owned by another worker. ``src`` collides with
  ``src/ui/app.tsx`` and with ``src/``, but not with ``src2/app.tsx``
  or ``src/ui2``: collision is by path segment, never by raw string
  prefix.
- Normalization: a leading ``./`` (possibly repeated) and a trailing
  ``/`` (possibly repeated) are stripped before comparison, so
  ``./src/ui/app.tsx``, ``src/ui/app.tsx`` and ``src/ui/app.tsx/`` all
  denote the same owned path.
- Clean relative paths only: every owned path must be a ``str`` that,
  after that normalization, is non-empty, relative (no leading ``/``),
  and contains no empty segment (``//``), no ``.`` segment, no ``..``
  segment, no ``.git`` segment, no backslash, and no control or
  whitespace padding. Segments such as ``.github``, ``.gitignore``,
  ``..hidden`` and ``a..b`` are clean: only exact segment equality
  with ``.``, ``..`` or ``.git`` is rejected. Normalization never
  repairs an absolute path or an interior ``.`` segment.
- Catalog-bound slugs: an assignment slug (``incoda`` when present,
  else ``slug``) must be an exact, case-sensitive member of the
  supplied available-slug list. Missing, empty, non-string, pluralized,
  upper-cased or whitespace-padded slugs are violations.

Helpers under test are total: ``is_clean_relative_path`` and
``paths_collide`` return ``False`` for non-string or dirty inputs
instead of raising, and dirty paths are reported by the clean-path
check rather than double-counted as collisions.

Fleet records on disk (``.star/fleet/*/waves/*.json`` and
``status.json``) carry ``workers`` with ``owned_paths`` but no slug
field, so the slug check is applied there only to records that carry
a slug; synthetic assignments exercise the slug rule unconditionally.

Available slugs are always derived from CATALOG.json and the
manifest directories on disk. No expected pack count is hardcoded.

Stdlib only (unittest, random, json, pathlib). All randomness comes
from ``random.Random`` with fixed seeds.
"""

import json
import pathlib
import random
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "CATALOG.json"

SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}

SEED = 20240917


def normalize_path(path):
    """Strip leading ``./`` runs and trailing ``/`` runs from a string.

    Absolute paths keep their leading slash and interior ``.`` or
    empty segments are preserved, so ``is_clean_relative_path`` still
    rejects them instead of normalization silently repairing them.
    """
    normalized = path
    while normalized.startswith("./"):
        normalized = normalized[2:]
    while len(normalized) > 1 and normalized.endswith("/"):
        normalized = normalized[:-1]
    return normalized


def is_clean_relative_path(path):
    """True iff path is a clean relative workspace path (total)."""
    if type(path) is not str:
        return False
    if not path or path != path.strip():
        return False
    for ch in path:
        if ord(ch) < 0x20 or ord(ch) == 0x7F or ch == "\\":
            return False
    normalized = normalize_path(path)
    if not normalized or normalized.startswith("/") or normalized.endswith("/"):
        return False
    for segment in normalized.split("/"):
        if segment in ("", ".", "..", ".git"):
            return False
    return True


def path_segments(path):
    """Segment tuple of the normalized path; empty tuple when dirty."""
    if not is_clean_relative_path(path):
        return ()
    return tuple(normalize_path(path).split("/"))


def paths_collide(left, right):
    """True iff two clean paths are equal or one is a segment prefix.

    Segment-prefix collision subsumes exact duplicates and every
    parent/child directory collision, in either direction.
    """
    left_segments = path_segments(left)
    right_segments = path_segments(right)
    if not left_segments or not right_segments:
        return False
    shorter, longer = sorted((left_segments, right_segments), key=len)
    return longer[: len(shorter)] == shorter


def oracle_collide(left, right):
    """Independent oracle: string-boundary prefix on normalized paths."""
    if not is_clean_relative_path(left) or not is_clean_relative_path(right):
        return False
    a = normalize_path(left)
    b = normalize_path(right)
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def find_collisions(assignments):
    """Sorted cross-worker collisions as (id_a, id_b, path_a, path_b)."""
    collisions = []
    for i in range(len(assignments)):
        for j in range(i + 1, len(assignments)):
            first, second = assignments[i], assignments[j]
            for path_a in first.get("owned_paths") or []:
                for path_b in second.get("owned_paths") or []:
                    if paths_collide(path_a, path_b):
                        sides = sorted(
                            (
                                (str(first.get("id")), normalize_path(path_a)),
                                (str(second.get("id")), normalize_path(path_b)),
                            )
                        )
                        collisions.append(
                            (sides[0][0], sides[1][0], sides[0][1], sides[1][1])
                        )
    return sorted(collisions)


def find_within_duplicates(assignments):
    """Sorted (worker_id, normalized_path) duplicated inside one worker."""
    duplicates = []
    for assignment in assignments:
        seen = set()
        repeated = set()
        for path in assignment.get("owned_paths") or []:
            if not is_clean_relative_path(path):
                continue
            normalized = normalize_path(path)
            if normalized in seen:
                repeated.add(normalized)
            seen.add(normalized)
        for normalized in sorted(repeated):
            duplicates.append((str(assignment.get("id")), normalized))
    return sorted(duplicates)


def find_duplicate_ids(assignments):
    """Sorted assignment ids that appear more than once."""
    seen = set()
    repeated = set()
    for assignment in assignments:
        worker_id = str(assignment.get("id"))
        if worker_id in seen:
            repeated.add(worker_id)
        seen.add(worker_id)
    return sorted(repeated)


_MISSING = object()


def assigned_slug(assignment):
    """The ``incoda`` slug when present, else ``slug``, else _MISSING."""
    if "incoda" in assignment:
        return assignment["incoda"]
    if "slug" in assignment:
        return assignment["slug"]
    return _MISSING


def slug_problems(assignments, available_slugs):
    """Sorted (worker_id, slug_repr) for slugs outside the available list."""
    available = set(available_slugs)
    problems = []
    for assignment in assignments:
        slug = assigned_slug(assignment)
        if slug is _MISSING:
            problems.append((str(assignment.get("id")), "<missing>"))
        elif type(slug) is not str or not slug or slug not in available:
            problems.append((str(assignment.get("id")), repr(slug)))
    return sorted(problems)


def discover_catalog_slugs():
    """Available slugs from CATALOG.json, in catalog order."""
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return [entry["slug"] for entry in catalog["packs"]]


def discover_manifest_slugs():
    """Available slugs from on-disk manifest pack directories, sorted."""
    slugs = []
    for child in sorted(ROOT.iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "manifest.json").is_file():
            slugs.append(child.name)
    return slugs


CLEAN_SEGMENTS = (
    "src",
    "tests",
    "docs",
    "ui",
    "core",
    "a",
    "ab",
    "a2",
    "x.ts",
    "app.tsx",
    ".github",
    ".gitignore",
    "..hidden",
    "a..b",
    "data",
)

DIRTY_PATHS = (
    "",
    " ",
    "/absolute/path.py",
    "/",
    "//server/share",
    "../escape.py",
    "a/../b.py",
    "..",
    ".",
    "./",
    "a/./b.py",
    "a//b.py",
    "a/",
    ".git",
    ".git/config",
    "a/.git/objects",
    "back\\slash.py",
    "a\\b.py",
    " padded.py",
    "padded.py ",
    "tab\tname.py",
    "new\nline.py",
    "C:/absolute.py",
)

NON_STRING_PATHS = (None, 0, 1, True, 3.5, b"src/a.py", ["src/a.py"], ("src",), {"src"})


def gen_clean_path(rng, max_depth=4):
    depth = rng.randint(1, max_depth)
    return "/".join(rng.choice(CLEAN_SEGMENTS) for _ in range(depth))


def gen_disjoint_workers(rng, worker_count):
    """Workers partitioned by distinct top-level segments: never collide."""
    tops = rng.sample(CLEAN_SEGMENTS, worker_count)
    workers = []
    for index, top in enumerate(tops):
        paths = [top]
        for _ in range(rng.randint(0, 2)):
            candidate = top + "/" + gen_clean_path(rng, max_depth=3)
            if candidate not in paths:
                paths.append(candidate)
        workers.append({"id": f"w{index}", "owned_paths": paths})
    return workers


class CleanPathPropertyTests(unittest.TestCase):
    def test_generated_clean_paths_are_accepted(self):
        rng = random.Random(SEED)
        for _ in range(500):
            path = gen_clean_path(rng)
            self.assertTrue(is_clean_relative_path(path), path)
            self.assertTrue(is_clean_relative_path("./" + path), path)
            self.assertTrue(is_clean_relative_path(path + "/"), path)
            self.assertTrue(
                is_clean_relative_path("./" + path + "//"), path
            )

    def test_dirty_paths_are_rejected(self):
        # "a/" and "C:/absolute.py" are pinned expectations: trailing
        # slash normalizes away, so "a/" alone is clean; adjust the
        # dirty list membership explicitly instead of assuming.
        for path in DIRTY_PATHS:
            with self.subTest(path=path):
                if path == "a/":
                    self.assertTrue(is_clean_relative_path(path), path)
                elif path == "C:/absolute.py":
                    # First segment "C:" is an ordinary segment on the
                    # POSIX workspace contract; pin that it is clean
                    # by segment rules or dirty by drive rule, exactly
                    # one way, and record the choice here.
                    self.assertTrue(is_clean_relative_path(path), path)
                else:
                    self.assertFalse(is_clean_relative_path(path), path)

    def test_non_string_paths_are_rejected_without_raising(self):
        for path in NON_STRING_PATHS:
            with self.subTest(path=repr(path)):
                self.assertFalse(is_clean_relative_path(path))
                self.assertFalse(paths_collide(path, "src/a.py"))
                self.assertFalse(paths_collide("src/a.py", path))

    def test_tricky_but_clean_segments(self):
        for path in (
            ".github/workflows/gate.yml",
            ".gitignore",
            "dir/.gitignore",
            "..hidden/file.py",
            "a..b/c.py",
            "a/.../b.py",
            ".hidden/file.py",
        ):
            with self.subTest(path=path):
                self.assertTrue(is_clean_relative_path(path), path)

    def test_normalization_never_repairs_dirty_paths(self):
        for path in ("/src/a.py", "src//a.py", "src/./a.py", "../a.py", "src/../a.py"):
            with self.subTest(path=path):
                self.assertFalse(is_clean_relative_path(normalize_path(path)), path)


class CollisionPropertyTests(unittest.TestCase):
    def test_exemplar_parent_child_and_duplicates_collide(self):
        colliding = [
            ("src", "src/ui/app.tsx"),
            ("src/ui/app.tsx", "src"),
            ("src/", "src/ui/app.tsx"),
            ("./src/ui/app.tsx", "src/ui"),
            ("src/a.ts", "src/a.ts"),
            ("./src/a.ts", "src/a.ts/"),
            ("a", "a/b/c/d.py"),
            ("src/ui", "src/ui/dashboard.css"),
        ]
        for left, right in colliding:
            with self.subTest(left=left, right=right):
                self.assertTrue(paths_collide(left, right), (left, right))

    def test_string_prefix_siblings_do_not_collide(self):
        disjoint = [
            ("src", "src2/app.tsx"),
            ("src/ui", "src/ui2/app.tsx"),
            ("src/a.ts", "src/a.ts.bak"),
            ("ab/c.py", "a/b.py"),
            ("tests/test_a.py", "tests/test_ab.py"),
            ("a/b", "a2/b"),
        ]
        for left, right in disjoint:
            with self.subTest(left=left, right=right):
                self.assertFalse(paths_collide(left, right), (left, right))

    def test_symmetry_and_oracle_agreement_on_seeded_pairs(self):
        rng = random.Random(SEED + 1)
        pool = [gen_clean_path(rng) for _ in range(48)]
        pool += [
            "src",
            "src/ui",
            "src/ui/app.tsx",
            "src2/app.tsx",
            "./src/ui/",
            "a",
            "ab",
        ]
        for left in pool:
            self.assertTrue(paths_collide(left, left), left)
            for right in pool:
                self.assertEqual(
                    paths_collide(left, right),
                    paths_collide(right, left),
                    (left, right),
                )
                self.assertEqual(
                    paths_collide(left, right),
                    oracle_collide(left, right),
                    (left, right),
                )
        for _ in range(1500):
            left = gen_clean_path(rng)
            right = gen_clean_path(rng)
            self.assertEqual(paths_collide(left, right), oracle_collide(left, right))
            if rng.random() < 0.3:
                right = left + "/" + gen_clean_path(rng, max_depth=2)
                self.assertTrue(paths_collide(left, right), (left, right))
            if rng.random() < 0.2:
                right = left + "2"
                self.assertFalse(paths_collide(left, right), (left, right))

    def test_every_ancestor_collides_with_descendant(self):
        rng = random.Random(SEED + 2)
        for _ in range(300):
            path = gen_clean_path(rng)
            segments = path.split("/")
            for cut in range(1, len(segments) + 1):
                ancestor = "/".join(segments[:cut])
                self.assertTrue(paths_collide(ancestor, path), (ancestor, path))
                self.assertTrue(paths_collide(path, ancestor), (path, ancestor))

    def test_normalization_invariance(self):
        rng = random.Random(SEED + 3)
        for _ in range(300):
            left = gen_clean_path(rng)
            right = gen_clean_path(rng)
            for variant_left in (left, "./" + left, left + "/", "./" + left + "//"):
                for variant_right in (right, "./" + right + "/"):
                    self.assertEqual(
                        paths_collide(variant_left, variant_right),
                        paths_collide(left, right),
                        (variant_left, variant_right),
                    )

    def test_dirty_paths_never_collide(self):
        rng = random.Random(SEED + 4)
        for _ in range(200):
            clean = gen_clean_path(rng)
            for dirty in DIRTY_PATHS:
                if is_clean_relative_path(dirty):
                    continue
                self.assertFalse(paths_collide(dirty, clean), (dirty, clean))
                self.assertFalse(paths_collide(clean, dirty), (clean, dirty))


class WaveValidationPropertyTests(unittest.TestCase):
    def test_empty_and_singleton_waves(self):
        self.assertEqual(find_collisions([]), [])
        self.assertEqual(find_collisions([{"id": "w1", "owned_paths": []}]), [])
        self.assertEqual(
            find_collisions([{"id": "w1", "owned_paths": ["src", "src/ui"]}]),
            [],
        )

    def test_within_worker_duplicates_are_flagged_separately(self):
        workers = [
            {"id": "w1", "owned_paths": ["src/a.py", "./src/a.py/", "src/b.py"]},
            {"id": "w2", "owned_paths": ["docs/guide.md"]},
        ]
        self.assertEqual(find_within_duplicates(workers), [("w1", "src/a.py")])
        self.assertEqual(find_collisions(workers), [])

    def test_disjoint_partitions_pass_and_injections_are_caught(self):
        rng = random.Random(SEED + 5)
        for _ in range(200):
            workers = gen_disjoint_workers(rng, rng.randint(2, 6))
            self.assertEqual(find_collisions(workers), [], workers)
            self.assertEqual(find_within_duplicates(workers), [], workers)
            self.assertEqual(find_duplicate_ids(workers), [], workers)

            victim = rng.choice(workers)
            other = rng.choice([w for w in workers if w is not victim])
            anchor = rng.choice(other["owned_paths"])
            mode = rng.choice(["duplicate", "descendant", "ancestor"])
            if mode == "duplicate":
                injected = anchor
            elif mode == "descendant":
                injected = normalize_path(anchor) + "/child.py"
            else:
                injected = normalize_path(anchor).split("/")[0]
            victim["owned_paths"].append(injected)
            collisions = find_collisions(workers)
            self.assertTrue(collisions, (mode, workers))
            flagged_pairs = {(c[0], c[1]) for c in collisions}
            self.assertIn(
                tuple(sorted((victim["id"], other["id"]))), flagged_pairs
            )

    def test_collision_set_is_shuffle_invariant(self):
        rng = random.Random(SEED + 6)
        for _ in range(120):
            workers = gen_disjoint_workers(rng, 4)
            workers[1]["owned_paths"].append(workers[0]["owned_paths"][0])
            # Unique paths per worker so shuffling within a worker is
            # observable only through the collision set.
            before = set(find_collisions(workers))
            self.assertTrue(before)
            shuffled = [dict(w, owned_paths=list(w["owned_paths"])) for w in workers]
            rng.shuffle(shuffled)
            for worker in shuffled:
                rng.shuffle(worker["owned_paths"])
            self.assertEqual(set(find_collisions(shuffled)), before)

    def test_duplicate_worker_ids_are_flagged(self):
        workers = [
            {"id": "w1", "owned_paths": ["a/x.py"]},
            {"id": "w1", "owned_paths": ["b/y.py"]},
            {"id": "w2", "owned_paths": ["c/z.py"]},
        ]
        self.assertEqual(find_duplicate_ids(workers), ["w1"])


class SlugCatalogPropertyTests(unittest.TestCase):
    def test_catalog_and_manifest_slug_lists_agree(self):
        catalog_slugs = discover_catalog_slugs()
        manifest_slugs = discover_manifest_slugs()
        self.assertTrue(catalog_slugs, "catalog slug list is empty")
        self.assertEqual(catalog_slugs, manifest_slugs)
        self.assertEqual(len(catalog_slugs), len(set(catalog_slugs)))
        for slug in catalog_slugs:
            with self.subTest(slug=slug):
                manifest = json.loads(
                    (ROOT / slug / "manifest.json").read_text(encoding="utf-8")
                )
                self.assertEqual(manifest.get("slug"), slug)

    def test_available_slugs_are_usable(self):
        available = discover_catalog_slugs()
        for slug in available:
            self.assertTrue(is_clean_relative_path(slug), slug)
            self.assertNotIn("/", slug)
            self.assertEqual(slug.strip(), slug)

    def test_every_available_slug_assigns_cleanly_when_sampled(self):
        available = discover_catalog_slugs()
        rng = random.Random(SEED + 7)
        for _ in range(300):
            workers = [
                {"id": f"w{i}", "incoda": rng.choice(available)}
                for i in range(rng.randint(1, 6))
            ]
            self.assertEqual(slug_problems(workers, available), [], workers)
            workers = [
                {"id": f"w{i}", "slug": w["incoda"]}
                for i, w in enumerate(workers)
            ]
            self.assertEqual(slug_problems(workers, available), [], workers)

    def test_mutated_slugs_are_rejected(self):
        available = discover_catalog_slugs()
        rng = random.Random(SEED + 8)
        mutations = []
        for slug in rng.sample(available, min(8, len(available))):
            mutations += [
                slug + "s",
                slug.upper(),
                slug[:-1] if len(slug) > 1 else slug + "x",
                " " + slug,
                slug + " ",
                "",
                slug + "/extra",
            ]
        mutations += [None, 0, True, b"slug", "none", "python-testing"]
        for mutated in mutations:
            with self.subTest(slug=repr(mutated)):
                # A mutation that coincidentally equals an available
                # slug (short slug sliced or case already upper) is
                # not a violation; pass only that exact coincidence.
                if type(mutated) is str and mutated in available:
                    continue
                workers = [{"id": "w1", "incoda": mutated}]
                self.assertTrue(slug_problems(workers, available), workers)

    def test_missing_and_mixed_slug_fields(self):
        available = discover_catalog_slugs()
        self.assertTrue(available)
        good = available[0]
        workers = [
            {"id": "w1", "incoda": good},
            {"id": "w2"},
            {"id": "w3", "incoda": "not-a-real-slug"},
            {"id": "w4", "slug": good},
        ]
        problems = slug_problems(workers, available)
        self.assertEqual([p[0] for p in problems], ["w2", "w3"])


class RealFleetRecordTests(unittest.TestCase):
    def _fleet_records(self):
        records = []
        patterns = (
            ".star/fleet/*/waves/wave-*.json",
            ".star/fleet/*/status.json",
        )
        for pattern in patterns:
            for path in sorted(ROOT.glob(pattern)):
                records.append((path, json.loads(path.read_text(encoding="utf-8"))))
        return records

    def test_fleet_records_are_pairwise_disjoint(self):
        available = discover_catalog_slugs()
        for path, data in self._fleet_records():
            with self.subTest(record=str(path.relative_to(ROOT))):
                workers = data.get("assignments") or data.get("workers") or []
                for worker in workers:
                    for owned in worker.get("owned_paths") or []:
                        self.assertTrue(is_clean_relative_path(owned), owned)
                self.assertEqual(find_collisions(workers), [])
                self.assertEqual(find_within_duplicates(workers), [])
                self.assertEqual(find_duplicate_ids(workers), [])
                slugged = [
                    w for w in workers if assigned_slug(w) is not _MISSING
                ]
                self.assertEqual(slug_problems(slugged, available), [])

    def test_router_bench_exemplar_wave(self):
        # incoda-router bench router-dev-01 wave, reduced to the
        # disjointness and clean-path clauses.
        workers = [
            {"id": "w1", "owned_paths": ["./src/ui/app.tsx"]},
            {"id": "w2", "owned_paths": ["src/ui"]},
            {"id": "w3", "owned_paths": ["../etc/passwd"]},
            {"id": "w4", "owned_paths": ["core/rule.ss.ts"]},
            {"id": "w5", "owned_paths": ["tests/test_a.py"]},
            {"id": "w6", "owned_paths": ["docs/ADR.md"]},
        ]
        for worker in workers:
            for owned in worker["owned_paths"]:
                if worker["id"] == "w3":
                    self.assertFalse(is_clean_relative_path(owned), owned)
                else:
                    self.assertTrue(is_clean_relative_path(owned), owned)
        clean_workers = [w for w in workers if w["id"] != "w3"]
        collisions = find_collisions(clean_workers)
        self.assertEqual(
            collisions, [("w1", "w2", "src/ui/app.tsx", "src/ui")]
        )


if __name__ == "__main__":
    unittest.main()
