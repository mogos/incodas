"""Seeded property and fuzz tests for manifest validation.

Stdlib unittest only. Validators under test:

- tools/incodafab.py ``validate_pack`` (in-process, for bulk fuzz)
- tools/incodafab.py ``validate`` CLI (subprocess, end to end)

Validator semantics pinned here are learned from that tool:

- tier allowlist is micro, standard, full; a missing or empty tier
  defaults to micro for schema mogos.incoda/1 and full otherwise.
- byte0_sha256 must equal the SHA-256 hexdigest of raw INCODA.md
  bytes; layers_sha256, when present, must equal the SHA-256 of the
  canonical recompilation of layers/*.md.
- schema must be mogos.incoda/1, /2, or /2.1; manifest slug must
  equal the directory name; visibility must be open_cleanroom;
  license must be Apache-2.0 or MIT.
- token_budget, when truthy, must not exceed the tier ceiling and
  the INCODA.md token estimate must fit within the effective budget.
- Malformed manifest JSON (truncation, invalid UTF-8, non-object
  JSON) is rejected through the validator error list, never through
  a leaked exception.

All randomness uses random.Random with fixed seeds. Packs are built
only in temporary directories. Real-tree discovery is dynamic: this
suite never hardcodes an exact number of packs in the repository.
"""

import hashlib
import importlib.util
import json
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"

SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}
TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
REQUIRED_5_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)
EM_DASH = chr(0x2014)


def load_validator():
    spec = importlib.util.spec_from_file_location("incodafab_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = load_validator()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def est_tokens(text):
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def effective_tier(manifest):
    return str(
        manifest.get("tier")
        or ("micro" if manifest.get("schema") == "mogos.incoda/1" else "full")
    )


def discover_manifest_packs(root):
    packs = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "manifest.json").exists():
            packs.append(child)
    return packs


def compile_layers_bytes_text(slug, version, tier, layer_texts):
    parts = [
        f"[INCODA-PREFIX: {slug} | v{version} | tier={tier} | "
        "IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
    ]
    for name in sorted(layer_texts):
        txt = unicodedata.normalize(
            "NFC", layer_texts[name].replace("\r\n", "\n")
        ).strip()
        parts.append(f"\n<!-- LAYER: {name} -->\n{txt}")
    parts.append("\n[INCODA-END]")
    return ("\n".join(parts).rstrip("\n") + "\n").encode("utf-8")


def layer_texts_for(slug):
    return {
        "00-persona.md": f"Fixture persona for {slug}: deterministic fuzz pack.",
        "01-rules.md": "Fixture rules: validation must be deterministic and total.",
        "02-skills.md": "Fixture skills: build synthetic packs in temp trees only.",
        "03-tools-scripts.md": "Fixture tools: run the validator in process and by CLI.",
        "04-exemplars.md": "Fixture exemplars: a minimal valid pack passes cleanly.",
    }


def bench_tasks(slug, kind):
    return [
        {
            "id": f"{slug}-{kind}-01",
            "prompt": f"Write a small helper for {kind} case one in {slug} today.",
            "oracle_kind": "python_exec",
        },
        {
            "id": f"{slug}-{kind}-02",
            "prompt": f"Write a small helper for {kind} case two in {slug} today.",
            "oracle_kind": "python_exec",
        },
    ]


def build_pack(tmp_root, slug="fuzz-pack", tier="standard", version="1.0.0",
               schema="mogos.incoda/2.1"):
    """Create one valid synthetic pack under tmp_root and return its path."""
    layer_texts = layer_texts_for(slug)
    compiled = compile_layers_bytes_text(slug, version, tier, layer_texts)
    pack = tmp_root / slug
    (pack / "layers").mkdir(parents=True)
    (pack / "bench").mkdir(parents=True)
    for name, txt in layer_texts.items():
        (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")
    (pack / "INCODA.md").write_bytes(compiled)
    manifest = {
        "schema": schema,
        "slug": slug,
        "title": f"Fixture Pack {slug}",
        "version": version,
        "tier": tier,
        "domain": "manifest_fuzz",
        "oracle_kind": "python_exec",
        "token_budget": TIER_CEILINGS[tier],
        "actual_tokens_est": est_tokens(compiled.decode("utf-8")),
        "byte0_sha256": sha256_bytes(compiled),
        "layers_sha256": sha256_bytes(compiled),
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }
    write_manifest(pack, manifest)
    for kind in ("dev", "unseen"):
        (pack / "bench" / f"{kind}.jsonl").write_text(
            "".join(json.dumps(t) + "\n" for t in bench_tasks(slug, kind)),
            encoding="utf-8",
        )
    return pack


def read_manifest(pack):
    return json.loads((pack / "manifest.json").read_text(encoding="utf-8"))


def write_manifest(pack, manifest):
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def mutate_manifest(pack, **changes):
    """Apply changes to a manifest; a value of None sentinel via DELETE."""
    manifest = read_manifest(pack)
    for key, value in changes.items():
        if value is DELETE:
            manifest.pop(key, None)
        else:
            manifest[key] = value
    write_manifest(pack, manifest)
    return manifest


class _Delete:
    pass


DELETE = _Delete()


def validate(pack):
    errs, summary = VALIDATOR.validate_pack(pack)
    return errs, summary


def assert_rejected(testcase, pack, needle=None):
    errs, _summary = validate(pack)
    testcase.assertIsInstance(errs, list)
    testcase.assertTrue(errs, f"expected rejection for {pack}, got clean validate")
    if needle is not None:
        joined = "\n".join(errs)
        testcase.assertIn(needle, joined)
    return errs


def assert_accepted(testcase, pack):
    errs, summary = validate(pack)
    testcase.assertEqual(errs, [], f"expected acceptance for {pack}")
    testcase.assertTrue(summary, f"expected summary for {pack}")
    return summary


class FuzzBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="manifest_fuzz_")
        self.tmp_root = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def fresh_pack(self, slug="fuzz-pack", **kwargs):
        return build_pack(self.tmp_root, slug=slug, **kwargs)


class TestValidSyntheticPacks(FuzzBase):
    def test_valid_pack_accepted_in_process(self):
        pack = self.fresh_pack()
        summary = assert_accepted(self, pack)
        self.assertEqual(summary["slug"], pack.name)
        self.assertEqual(summary["tier"], "standard")
        self.assertEqual(
            summary["byte0_sha256"],
            sha256_bytes((pack / "INCODA.md").read_bytes()),
        )

    def test_each_valid_tier_accepted_when_recompiled(self):
        for tier in ("micro", "standard", "full"):
            with self.subTest(tier=tier):
                pack = build_pack(self.tmp_root, slug=f"tier-{tier}", tier=tier)
                summary = assert_accepted(self, pack)
                self.assertEqual(summary["tier"], tier)

    def test_each_valid_schema_accepted(self):
        for idx, schema in enumerate(("mogos.incoda/1", "mogos.incoda/2", "mogos.incoda/2.1")):
            with self.subTest(schema=schema):
                pack = build_pack(
                    self.tmp_root, slug=f"schema-{idx}", schema=schema
                )
                assert_accepted(self, pack)

    def test_seeded_valid_title_and_domain_mutations_still_accepted(self):
        rng = random.Random(20240117)
        pack = self.fresh_pack()
        for i in range(12):
            with self.subTest(i=i):
                mutate_manifest(
                    pack,
                    title=" ".join(rng.choice(["alpha", "beta", "gamma"])
                                   for _ in range(rng.randint(1, 4))),
                    domain="domain-" + str(rng.randrange(1000)),
                )
                assert_accepted(self, pack)

    def test_omitted_tier_defaults_break_layer_parity(self):
        # Validator defaults a missing tier to full for schema /2.1. The
        # fixture budget (standard cap) still fits under the full cap, and
        # layer parity is unaffected because compilation also defaults the
        # header tier the same way only when tier is absent at compile time;
        # here the shipped INCODA header says standard, so omission of the
        # manifest tier alone changes the recompiled header. Pin the real
        # behaviour: rejection must name the out-of-sync layer parity error.
        pack = self.fresh_pack()
        mutate_manifest(pack, tier=DELETE)
        assert_rejected(self, pack, "out of sync with layers")


class TestMalformedManifestJSON(FuzzBase):
    def test_every_truncation_of_manifest_rejected(self):
        pack = self.fresh_pack()
        raw = json.dumps(read_manifest(pack)).encode("utf-8")
        for cut in range(len(raw)):
            with self.subTest(cut=cut):
                (pack / "manifest.json").write_bytes(raw[:cut])
                assert_rejected(self, pack)

    def test_empty_and_whitespace_manifest_rejected(self):
        pack = self.fresh_pack()
        for payload in (b"", b"   \n\t", b"\n\n\n"):
            with self.subTest(payload=payload):
                (pack / "manifest.json").write_bytes(payload)
                assert_rejected(self, pack, "invalid manifest.json")

    def test_invalid_utf8_manifest_rejected_without_leak(self):
        pack = self.fresh_pack()
        for payload in (b"\xff\xfe{}", b'{"slug": "\xff"}', b"\x80\x80\x80"):
            with self.subTest(payload=payload):
                (pack / "manifest.json").write_bytes(payload)
                assert_rejected(self, pack, "not valid UTF-8")

    def test_non_object_json_rejected(self):
        pack = self.fresh_pack()
        for payload in ("[]", "[1, 2]", '"text"', "42", "3.5", "null", "true"):
            with self.subTest(payload=payload):
                (pack / "manifest.json").write_text(payload, encoding="utf-8")
                assert_rejected(self, pack, "must be a JSON object")

    def test_trailing_garbage_after_json_rejected(self):
        pack = self.fresh_pack()
        raw = json.dumps(read_manifest(pack))
        for suffix in (" garbage", "{}", "\x00", " ]"):
            with self.subTest(suffix=suffix):
                (pack / "manifest.json").write_text(raw + suffix, encoding="utf-8")
                assert_rejected(self, pack, "invalid manifest.json")

    def test_seeded_bitflips_never_leak_exceptions(self):
        # Total-function property: every mutated manifest either validates
        # cleanly (a benign flip, for example inside a title string) or is
        # rejected through the error list. No other exception may escape.
        rng = random.Random(1234)
        pack = self.fresh_pack()
        base = (pack / "manifest.json").read_bytes()
        for i in range(160):
            buf = bytearray(base)
            for _ in range(rng.randint(1, 3)):
                pos = rng.randrange(len(buf))
                buf[pos] ^= 1 << rng.randrange(8)
            (pack / "manifest.json").write_bytes(bytes(buf))
            try:
                errs, _summary = validate(pack)
            except Exception as exc:
                self.fail(f"leaked {type(exc).__name__} on flip case {i}: {exc}")
            self.assertIsInstance(errs, list)

    def test_seeded_random_bytes_never_leak_exceptions(self):
        rng = random.Random(99)
        pack = self.fresh_pack()
        alphabet = b'{}[]",:0123456789truefalsn \n\x00\xffescu'
        for i in range(80):
            payload = bytes(rng.choice(alphabet) for _ in range(rng.randint(0, 60)))
            (pack / "manifest.json").write_bytes(payload)
            try:
                errs, _summary = validate(pack)
            except Exception as exc:
                self.fail(f"leaked {type(exc).__name__} on random case {i}: {exc}")
            self.assertIsInstance(errs, list)
            self.assertTrue(errs, f"random payload unexpectedly accepted: {payload!r}")


class TestMissingKeys(FuzzBase):
    def test_missing_required_keys_rejected(self):
        cases = [
            ("schema", "manifest schema must be"),
            ("slug", "!= dir"),
            ("visibility", "visibility must be open_cleanroom"),
            ("license", "license must be Apache-2.0 or MIT"),
            ("byte0_sha256", "byte0_sha256 mismatch"),
        ]
        for key, needle in cases:
            with self.subTest(key=key):
                pack = build_pack(self.tmp_root, slug=f"missing-{key}")
                # slugs with dots in unpacked names are fine as dir names;
                # schema key contains no dot, all cases are plain dir names.
                mutate_manifest(pack, **{key: DELETE})
                assert_rejected(self, pack, needle)

    def test_missing_version_rejected_via_layer_parity(self):
        pack = self.fresh_pack(slug="missing-version")
        mutate_manifest(pack, version=DELETE)
        assert_rejected(self, pack, "out of sync with layers")

    def test_wrong_slug_rejected(self):
        pack = self.fresh_pack(slug="real-slug")
        for bad in ("other-slug", "", None, 7, ["real-slug"]):
            with self.subTest(bad=bad):
                mutate_manifest(pack, slug=bad)
                assert_rejected(self, pack, "!= dir")


class TestBadTiersAndBudgets(FuzzBase):
    def test_bad_tier_strings_rejected(self):
        pack = self.fresh_pack()
        for bad in ("compact", "MICRO", "Full", "medium", "micro ", " full", "x-full"):
            with self.subTest(bad=bad):
                mutate_manifest(pack, tier=bad)
                assert_rejected(self, pack, f"unknown tier '{bad}'")

    def test_bad_tier_types_rejected(self):
        pack = self.fresh_pack()
        for bad in (123, 2.1, True, ["full"], {"name": "full"}):
            with self.subTest(bad=bad):
                mutate_manifest(pack, tier=bad)
                errs = assert_rejected(self, pack)
                self.assertTrue(
                    any("unknown tier" in e for e in errs), errs
                )

    def test_token_budget_oracle_seeded(self):
        # Oracle mirrors validate_pack: truthy budget must fit the tier cap
        # and the token estimate; falsy budget (0) defaults to the cap.
        rng = random.Random(4242)
        pack = self.fresh_pack()
        tok_est = est_tokens((pack / "INCODA.md").read_text(encoding="utf-8"))
        cap = TIER_CEILINGS["standard"]
        for i in range(60):
            budget = rng.choice([
                0, 1, tok_est - 1, tok_est, tok_est + 1, cap - 1, cap, cap + 1,
                cap * 2, -1, -1000, rng.randint(0, cap * 2 + 100),
            ])
            with self.subTest(i=i, budget=budget):
                mutate_manifest(pack, token_budget=budget)
                if budget and (budget > cap or tok_est > min(budget, cap)):
                    assert_rejected(self, pack)
                else:
                    assert_accepted(self, pack)

    def test_unknown_schema_rejected(self):
        pack = self.fresh_pack()
        for bad in ("mogos.incoda/3", "mogos.incoda/", "", "other", None, 2.1, ["mogos.incoda/2.1"]):
            with self.subTest(bad=bad):
                mutate_manifest(pack, schema=bad)
                assert_rejected(self, pack, "manifest schema must be")

    def test_bad_visibility_and_license_rejected(self):
        pack = self.fresh_pack()
        for key, bad_values, needle in (
            ("visibility", ("private", "", None, "open-cleanroom"), "visibility must be"),
            ("license", ("GPL-3.0", "", None, "apache-2.0"), "license must be"),
        ):
            for bad in bad_values:
                with self.subTest(key=key, bad=bad):
                    mutate_manifest(pack, **{key: bad})
                    assert_rejected(self, pack, needle)


class TestStaleHashes(FuzzBase):
    def test_stale_byte0_variants_rejected(self):
        pack = self.fresh_pack()
        correct = read_manifest(pack)["byte0_sha256"]
        stale_values = [
            "0" * 64,
            correct.upper(),
            correct[:-1] + ("0" if correct[-1] != "0" else "1"),
            correct[:32],
            "",
            None,
            0,
            "z" * 64,
        ]
        for bad in stale_values:
            with self.subTest(bad=bad):
                mutate_manifest(pack, byte0_sha256=bad)
                assert_rejected(self, pack, "byte0_sha256 mismatch")

    def test_correct_byte0_accepted_again_after_stale(self):
        pack = self.fresh_pack()
        correct = sha256_bytes((pack / "INCODA.md").read_bytes())
        mutate_manifest(pack, byte0_sha256="0" * 64)
        assert_rejected(self, pack, "byte0_sha256 mismatch")
        mutate_manifest(pack, byte0_sha256=correct)
        assert_accepted(self, pack)

    def test_stale_layers_sha_rejected(self):
        pack = self.fresh_pack()
        for bad in ("0" * 64, "", None):
            with self.subTest(bad=bad):
                mutate_manifest(pack, layers_sha256=bad)
                errs, _summary = validate(pack)
                if bad:
                    self.assertTrue(
                        any("layers_sha256 mismatch" in e for e in errs), errs
                    )
                else:
                    # Absent or empty layers_sha256 is tolerated by the
                    # validator guard; pin that behaviour explicitly.
                    self.assertEqual(errs, [])

    def test_incoda_body_tamper_detected_as_stale(self):
        pack = self.fresh_pack()
        incoda = pack / "INCODA.md"
        raw = incoda.read_bytes()
        mutated = raw.replace(b"Fixture persona", b"Fixture Xersona", 1)
        self.assertNotEqual(mutated, raw)
        incoda.write_bytes(mutated)
        errs = assert_rejected(self, pack, "byte0_sha256 mismatch")
        self.assertTrue(any("out of sync with layers" in e for e in errs), errs)

    def test_layer_tamper_without_recompile_detected(self):
        pack = self.fresh_pack()
        layer = pack / "layers" / "01-rules.md"
        layer.write_text(
            layer.read_text(encoding="utf-8") + "An extra tampered line.\n",
            encoding="utf-8",
        )
        assert_rejected(self, pack, "out of sync with layers")

    def test_missing_layer_file_rejected(self):
        pack = self.fresh_pack()
        (pack / "layers" / "02-skills.md").unlink()
        assert_rejected(self, pack, "missing required 5-layer files")

    def test_extra_layer_file_rejected(self):
        pack = self.fresh_pack()
        (pack / "layers" / "05-extra.md").write_text("Extra layer text.\n", encoding="utf-8")
        assert_rejected(self, pack, "out of sync with layers")

    def test_incoda_framing_mutations_rejected(self):
        pack = self.fresh_pack()
        incoda = pack / "INCODA.md"
        original = incoda.read_bytes()
        cases = [
            ("no trailing newline", original.rstrip(b"\n")),
            ("double trailing newline", original + b"\n"),
            ("bom prefix", b"\xef\xbb\xbf" + original),
            ("crlf endings", original.replace(b"\n", b"\r\n")),
            ("bad header", original.replace(b"[INCODA-PREFIX:", b"[INCODA-BAD:", 1)),
            ("bad footer", original.replace(b"[INCODA-END]", b"[INCODA-STOP]")),
        ]
        for name, payload in cases:
            with self.subTest(case=name):
                incoda.write_bytes(payload)
                assert_rejected(self, pack)
        incoda.write_bytes(original)
        assert_accepted(self, pack)

    def test_em_dash_in_incoda_rejected(self):
        pack = self.fresh_pack()
        incoda = pack / "INCODA.md"
        text = incoda.read_text(encoding="utf-8")
        incoda.write_text(text.replace("Fixture rules", "Fixture " + EM_DASH + " rules", 1),
                          encoding="utf-8")
        errs = assert_rejected(self, pack)
        self.assertTrue(any("em dash" in e for e in errs), errs)

    def test_em_dash_in_manifest_rejected(self):
        pack = self.fresh_pack()
        manifest = read_manifest(pack)
        manifest["title"] = "Fixture " + EM_DASH + " Pack"
        # ensure_ascii=False so the raw bytes carry the literal em dash
        # the validator scans for; the default escaping would hide it.
        (pack / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        errs = assert_rejected(self, pack)
        self.assertTrue(any("em dash" in e for e in errs), errs)


class TestSeededFieldFuzz(FuzzBase):
    def test_random_field_replacements_match_oracle(self):
        # Randomly replace one validated field at a time. The oracle is
        # derived from the documented validator rules for those fields;
        # tier and version are excluded here because changing them also
        # changes the recompiled INCODA.md header (covered separately).
        rng = random.Random(777)
        slug = "oracle-pack"
        pack = self.fresh_pack(slug=slug)
        correct_sha = sha256_bytes((pack / "INCODA.md").read_bytes())
        tok_est = est_tokens((pack / "INCODA.md").read_text(encoding="utf-8"))
        cap = TIER_CEILINGS["standard"]
        pools = {
            "schema": (["mogos.incoda/1", "mogos.incoda/2", "mogos.incoda/2.1",
                        "mogos.incoda/9", "", None], {"mogos.incoda/1", "mogos.incoda/2", "mogos.incoda/2.1"}),
            "slug": ([slug, "wrong-slug", "", None, 3], None),
            "visibility": (["open_cleanroom", "private", "", None], None),
            "license": (["Apache-2.0", "MIT", "GPL-3.0", "", None], None),
            "byte0_sha256": ([correct_sha, "0" * 64, "", None], None),
            "layers_sha256": ([correct_sha, "f" * 64], None),
            "token_budget": ([cap, cap + 1, tok_est, tok_est - 1, 0, -5], None),
        }

        def oracle_ok(field, value):
            if field == "schema":
                return value in ("mogos.incoda/1", "mogos.incoda/2", "mogos.incoda/2.1")
            if field == "slug":
                return value == slug
            if field == "visibility":
                return value == "open_cleanroom"
            if field == "license":
                return value in ("Apache-2.0", "MIT")
            if field == "byte0_sha256":
                return value == correct_sha
            if field == "layers_sha256":
                return value == correct_sha
            if field == "token_budget":
                if not value:
                    return True
                return value <= cap and tok_est <= min(value, cap)
            raise AssertionError(field)

        fields = sorted(pools)
        for i in range(120):
            field = fields[rng.randrange(len(fields))]
            value = pools[field][0][rng.randrange(len(pools[field][0]))]
            with self.subTest(i=i, field=field, value=value):
                manifest = read_manifest(pack)
                manifest[field] = value
                write_manifest(pack, manifest)
                errs, _summary = validate(pack)
                if oracle_ok(field, value):
                    self.assertEqual(errs, [], f"oracle expected accept for {field}={value!r}")
                else:
                    self.assertTrue(errs, f"oracle expected reject for {field}={value!r}")
                # Reset the mutated field for the next iteration.
                manifest[field] = {
                    "schema": "mogos.incoda/2.1",
                    "slug": slug,
                    "visibility": "open_cleanroom",
                    "license": "Apache-2.0",
                    "byte0_sha256": correct_sha,
                    "layers_sha256": correct_sha,
                    "token_budget": cap,
                }[field]
                write_manifest(pack, manifest)

    def test_seeded_incoda_bitflips_rejected_or_structural(self):
        rng = random.Random(31337)
        pack = self.fresh_pack(slug="flip-pack")
        incoda = pack / "INCODA.md"
        original = incoda.read_bytes()
        for i in range(40):
            buf = bytearray(original)
            for _ in range(rng.randint(1, 2)):
                pos = rng.randrange(len(buf))
                buf[pos] ^= 1 << rng.randrange(8)
            incoda.write_bytes(bytes(buf))
            try:
                errs, _summary = validate(pack)
            except Exception as exc:
                self.fail(f"leaked {type(exc).__name__} on INCODA flip {i}: {exc}")
            self.assertTrue(errs, f"INCODA flip {i} unexpectedly accepted")
        incoda.write_bytes(original)
        assert_accepted(self, pack)


class TestDynamicDiscovery(FuzzBase):
    def test_temp_discovery_matches_generated_packs(self):
        rng = random.Random(555)
        generated = []
        for i in range(rng.randint(2, 5)):
            slug = f"dyn-pack-{i}"
            generated.append(build_pack(self.tmp_root, slug=slug))
        # Non-pack neighbours must be ignored by discovery.
        (self.tmp_root / "not-a-pack").mkdir()
        (self.tmp_root / "tools").mkdir()
        discovered = discover_manifest_packs(self.tmp_root)
        self.assertEqual([p.name for p in discovered], sorted(p.name for p in generated))
        self.assertEqual(len(discovered), len(generated))

    def test_real_tree_discovery_is_dynamic_and_consistent(self):
        self.assertTrue(TOOL.is_file(), f"missing tool: {TOOL}")
        packs = discover_manifest_packs(ROOT)
        self.assertTrue(packs, "dynamic discovery found no packs in real tree")
        slugs = [p.name for p in packs]
        self.assertEqual(slugs, sorted(slugs))
        self.assertEqual(len(slugs), len(set(slugs)))
        for pack in packs:
            with self.subTest(pack=pack.name):
                manifest = json.loads(
                    (pack / "manifest.json").read_text(encoding="utf-8")
                )
                self.assertIsInstance(manifest, dict)
                self.assertEqual(manifest.get("slug"), pack.name)


class TestSubprocessEndToEnd(FuzzBase):
    def _install_tool(self):
        tools_dir = self.tmp_root / "tools"
        tools_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(TOOL, tools_dir / "incodafab.py")
        return tools_dir / "incodafab.py"

    def _run_validate(self, *extra):
        return subprocess.run(
            [sys.executable, str(self.tmp_root / "tools" / "incodafab.py"),
             "validate", "--min-packs", "1", *extra],
            cwd=str(self.tmp_root),
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_valid_synthetic_root_passes_cli(self):
        self._install_tool()
        build_pack(self.tmp_root, slug="cli-valid")
        result = self._run_validate()
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        self.assertIn("VALIDATED 1 Incoda packs cleanly", result.stdout)

    def test_malformed_manifest_fails_cli(self):
        self._install_tool()
        pack = build_pack(self.tmp_root, slug="cli-bad")
        (pack / "manifest.json").write_bytes(b'{"slug": ')
        result = self._run_validate()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("invalid manifest.json", result.stdout + result.stderr)

    def test_stale_byte0_and_bad_tier_fail_cli(self):
        self._install_tool()
        pack = build_pack(self.tmp_root, slug="cli-stale")
        mutate_manifest(pack, tier="compact", byte0_sha256="0" * 64)
        result = self._run_validate()
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("unknown tier 'compact'", combined)
        self.assertIn("byte0_sha256 mismatch", combined)


if __name__ == "__main__":
    unittest.main()
