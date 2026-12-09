"""Mutation-escape tests for pack validation in tools/incodafab.py.

Self-contained stdlib unittest suite. Each test builds one hermetic
valid mirror pack in a temporary directory using the real helpers from
tools/incodafab.py (compile_layers_bytes, sha256_bytes, est_tokens,
validate_pack, loaded by file path, plus the real CLI for one
integration check), then applies exactly one fault mutant and asserts
the validator rejects it with the specific error for that fault.

Mutants covered:
- remove one required layer file (each of the five layers in turn)
- alter the tier to an unknown value
- alter the tier so token_budget exceeds the new tier ceiling
  (INCODA.md recompiled correctly, so only the tier-cap check fires)
- corrupt byte0_sha256 in manifest.json (single flipped hex digit)
- corrupt layers_sha256 in manifest.json (single flipped hex digit)
- truncate INCODA.md to half its bytes
- swap the header and footer lines of INCODA.md
- corrupt only the header marker
- corrupt only the footer marker
- exceed the global token ceiling (correctly compiled and hashed)
- pack at exactly the token ceiling passes, ceiling plus one token
  fails (boundary pair that kills a ">=" flip of the ceiling check)

No repository pack count is hardcoded anywhere in this file: the
mirror always contains exactly the one fixture pack it builds.
"""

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
TOOL = ROOT / "tools" / "incodafab.py"

SLUG = "fixture-pack"
VERSION = "1.0.0"
BASE_TIER = "full"
TOKEN_CEILING = 15000
TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
REQUIRED_5_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)
BASE_LAYER_TEXTS = {
    "00-persona.md": "Fixture persona text for deterministic validation packs.",
    "01-rules.md": "Fixture rules text: keep validation deterministic and small.",
    "02-skills.md": "Fixture skills text: build mirrors in temporary trees only.",
    "03-tools-scripts.md": "Fixture tools text: run the real validator helpers.",
    "04-exemplars.md": "Fixture exemplars text: a minimal valid pack passes cleanly.",
}
BENCH_TASKS = {
    "dev": [
        {
            "id": "fixture-dev-01",
            "prompt": "Write a small python function that adds two integers.",
            "oracle_kind": "python_exec",
        },
        {
            "id": "fixture-dev-02",
            "prompt": "Write a small python function that multiplies two integers.",
            "oracle_kind": "python_exec",
        },
    ],
    "unseen": [
        {
            "id": "fixture-unseen-01",
            "prompt": "Implement a python helper that reverses a short string.",
            "oracle_kind": "python_exec",
        },
        {
            "id": "fixture-unseen-02",
            "prompt": "Implement a python helper that counts vowels in a word.",
            "oracle_kind": "python_exec",
        },
    ],
}


def load_tool_module():
    spec = importlib.util.spec_from_file_location("incodafab_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


INCODA = load_tool_module()


def read_manifest(pack):
    return json.loads((pack / "manifest.json").read_text(encoding="utf-8"))


def write_manifest(pack, manifest):
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def build_valid_pack(tmp_root, tier=BASE_TIER, token_budget=None, target_len=None):
    """Build one valid fixture pack under tmp_root using real helpers.

    target_len, when given, pads the last layer so the compiled
    INCODA.md is exactly target_len bytes (used for the token-ceiling
    boundary pair). Returns the pack directory.
    """
    if token_budget is None:
        token_budget = TIER_CEILINGS[tier]
    pack = pathlib.Path(tmp_root) / SLUG
    (pack / "layers").mkdir(parents=True)
    (pack / "bench").mkdir(parents=True)
    layer_texts = dict(BASE_LAYER_TEXTS)
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": SLUG,
        "title": "Fixture Pack",
        "version": VERSION,
        "tier": tier,
        "token_budget": token_budget,
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }

    def write_layers(texts):
        for name, txt in texts.items():
            (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")

    write_layers(layer_texts)
    compiled, _names = INCODA.compile_layers_bytes(pack, manifest)
    if target_len is not None:
        filler_len = target_len - len(compiled)
        if filler_len <= 0:
            raise ValueError("target_len must exceed the unpadded compiled length")
        # The "\n" separator contributes one byte, so the x-run is one shorter.
        layer_texts["04-exemplars.md"] = (
            BASE_LAYER_TEXTS["04-exemplars.md"] + "\n" + ("x" * (filler_len - 1))
        )
        write_layers(layer_texts)
        compiled, _names = INCODA.compile_layers_bytes(pack, manifest)
        if len(compiled) != target_len:
            raise AssertionError(
                f"padding miss: compiled {len(compiled)} bytes, want {target_len}"
            )
    (pack / "INCODA.md").write_bytes(compiled)
    manifest["byte0_sha256"] = INCODA.sha256_bytes(compiled)
    manifest["layers_sha256"] = INCODA.sha256_bytes(compiled)
    manifest["actual_tokens_est"] = INCODA.est_tokens(compiled.decode("utf-8"))
    write_manifest(pack, manifest)
    for split, tasks in BENCH_TASKS.items():
        (pack / "bench" / f"{split}.jsonl").write_text(
            "".join(json.dumps(task) + "\n" for task in tasks), encoding="utf-8"
        )
    return pack


class MutationEscapeBase(unittest.TestCase):
    def run_mutant(self, mutate, expect_valid_before=True, **build_kwargs):
        """Build a fresh pack, optionally require pre-mutation validity.

        The token-ceiling fixture is invalid by construction (that is
        the fault), so that one test passes expect_valid_before=False
        and relies on the exactly-at-ceiling control test instead.
        """
        with tempfile.TemporaryDirectory(prefix="incoda_mutant_") as td:
            pack = build_valid_pack(pathlib.Path(td), **build_kwargs)
            if expect_valid_before:
                pre_errs, _summary = INCODA.validate_pack(pack)
                self.assertEqual(
                    pre_errs, [], "fixture pack must be valid before mutation"
                )
            mutate(pack)
            errs, summary = INCODA.validate_pack(pack)
            return errs, summary


class TestUnmutatedMirror(MutationEscapeBase):
    def test_valid_mirror_passes_with_exact_summary(self):
        with tempfile.TemporaryDirectory(prefix="incoda_valid_") as td:
            pack = build_valid_pack(pathlib.Path(td))
            raw = (pack / "INCODA.md").read_bytes()
            text = raw.decode("utf-8")
            lines = text.splitlines()
            # Hand-computed exact header, footer, and layer marker order.
            self.assertEqual(
                lines[0],
                "[INCODA-PREFIX: fixture-pack | v1.0.0 | tier=full | "
                "IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]",
            )
            self.assertEqual(lines[-1], "[INCODA-END]")
            markers = [
                line for line in lines if line.startswith("<!-- LAYER: ")
            ]
            self.assertEqual(
                markers,
                [f"<!-- LAYER: {name} -->" for name in REQUIRED_5_LAYERS],
            )
            # Independent hash recomputation (hashlib, not the tool helper).
            self.assertEqual(
                read_manifest(pack)["byte0_sha256"],
                hashlib.sha256(raw).hexdigest(),
            )
            errs, summary = INCODA.validate_pack(pack)
            self.assertEqual(errs, [])
            self.assertEqual(summary["slug"], SLUG)
            self.assertEqual(summary["tier"], "full")
            self.assertEqual(summary["byte0_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertGreater(summary["tokens_est"], 1)
            self.assertLessEqual(summary["tokens_est"], TOKEN_CEILING)

    def test_real_cli_validates_mirror_and_rejects_footer_mutant(self):
        with tempfile.TemporaryDirectory(prefix="incoda_cli_") as td:
            tmp_root = pathlib.Path(td)
            pack = build_valid_pack(tmp_root)
            tools_dir = tmp_root / "tools"
            tools_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(TOOL, tools_dir / "incodafab.py")
            tool_copy = tools_dir / "incodafab.py"

            def run_cli():
                return subprocess.run(
                    [
                        sys.executable,
                        str(tool_copy),
                        "validate",
                        "--root",
                        str(tmp_root),
                    ],
                    cwd=str(tmp_root),
                    capture_output=True,
                    text=True,
                    timeout=60,
                )

            ok = run_cli()
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn("VALIDATED", ok.stdout)

            incoda = pack / "INCODA.md"
            text = incoda.read_text(encoding="utf-8").replace(
                "[INCODA-END]", "[INCODA-STOP]"
            )
            incoda.write_text(text, encoding="utf-8")
            bad = run_cli()
            combined = bad.stdout + bad.stderr
            self.assertNotEqual(bad.returncode, 0, combined)
            self.assertIn("final line must be [INCODA-END]", combined)


class TestLayerRemovalMutants(MutationEscapeBase):
    def test_removing_each_single_layer_is_rejected(self):
        for name in REQUIRED_5_LAYERS:
            with self.subTest(removed_layer=name):

                def mutate(pack, layer=name):
                    (pack / "layers" / layer).unlink()

                errs, _summary = self.run_mutant(mutate)
                combined = "\n".join(errs)
                self.assertIn("missing required 5-layer files", combined)
                self.assertIn(name, combined)


class TestTierMutants(MutationEscapeBase):
    def test_unknown_tier_is_rejected(self):
        def mutate(pack):
            man = read_manifest(pack)
            man["tier"] = "compact"
            write_manifest(pack, man)

        errs, _summary = self.run_mutant(mutate)
        self.assertIn("unknown tier 'compact'", "\n".join(errs))

    def test_tier_cap_escape_is_rejected_when_only_cap_logic_fires(self):
        # Recompile with tier=micro and correct hashes so the pack is
        # internally consistent except token_budget (15000) exceeds
        # the micro ceiling (2500). A validator mutant that drops or
        # miscompares the tier-cap check lets this pack through.
        def mutate(pack):
            man = read_manifest(pack)
            man["tier"] = "micro"
            man["token_budget"] = TIER_CEILINGS["full"]
            write_manifest(pack, man)
            compiled, _names = INCODA.compile_layers_bytes(pack, man)
            (pack / "INCODA.md").write_bytes(compiled)
            man["byte0_sha256"] = INCODA.sha256_bytes(compiled)
            man["layers_sha256"] = INCODA.sha256_bytes(compiled)
            man["actual_tokens_est"] = INCODA.est_tokens(
                compiled.decode("utf-8")
            )
            write_manifest(pack, man)

        errs, _summary = self.run_mutant(mutate)
        combined = "\n".join(errs)
        self.assertIn(
            "token_budget (15000) exceeds tier 'micro' ceiling (2500)", combined
        )
        # Single fault: no other validation class may fire.
        self.assertEqual(len(errs), 1, combined)


class TestHashCorruptionMutants(MutationEscapeBase):
    @staticmethod
    def flip_first_hex_digit(value):
        return ("0" if value[0] != "0" else "1") + value[1:]

    def test_corrupt_byte0_sha_is_rejected(self):
        def mutate(pack):
            man = read_manifest(pack)
            corrupted = self.flip_first_hex_digit(man["byte0_sha256"])
            self.assertNotEqual(corrupted, man["byte0_sha256"])
            self.assertEqual(len(corrupted), 64)
            man["byte0_sha256"] = corrupted
            write_manifest(pack, man)

        errs, _summary = self.run_mutant(mutate)
        self.assertIn("byte0_sha256 mismatch", "\n".join(errs))

    def test_corrupt_layers_sha_is_rejected(self):
        def mutate(pack):
            man = read_manifest(pack)
            corrupted = self.flip_first_hex_digit(man["layers_sha256"])
            self.assertNotEqual(corrupted, man["layers_sha256"])
            man["layers_sha256"] = corrupted
            write_manifest(pack, man)

        errs, _summary = self.run_mutant(mutate)
        self.assertIn("layers_sha256 mismatch", "\n".join(errs))


class TestIncodaContentMutants(MutationEscapeBase):
    def test_truncated_incoda_is_rejected(self):
        def mutate(pack):
            incoda = pack / "INCODA.md"
            raw = incoda.read_bytes()
            incoda.write_bytes(raw[: len(raw) // 2])

        errs, _summary = self.run_mutant(mutate)
        combined = "\n".join(errs)
        self.assertIn("final line must be [INCODA-END]", combined)

    def test_swapped_header_and_footer_lines_are_rejected(self):
        def mutate(pack):
            incoda = pack / "INCODA.md"
            lines = incoda.read_text(encoding="utf-8").splitlines()
            lines[0], lines[-1] = lines[-1], lines[0]
            self.assertEqual(lines[0], "[INCODA-END]")
            incoda.write_text("\n".join(lines) + "\n", encoding="utf-8")

        errs, _summary = self.run_mutant(mutate)
        combined = "\n".join(errs)
        self.assertIn("line 1 must start with [INCODA-PREFIX:", combined)
        self.assertIn("final line must be [INCODA-END]", combined)

    def test_corrupt_header_marker_only_is_rejected(self):
        def mutate(pack):
            incoda = pack / "INCODA.md"
            text = incoda.read_text(encoding="utf-8")
            text = text.replace("[INCODA-PREFIX:", "[INCODA-PREFIX;", 1)
            incoda.write_text(text, encoding="utf-8")

        errs, _summary = self.run_mutant(mutate)
        self.assertIn(
            "line 1 must start with [INCODA-PREFIX:", "\n".join(errs)
        )

    def test_corrupt_footer_marker_only_is_rejected(self):
        def mutate(pack):
            incoda = pack / "INCODA.md"
            text = incoda.read_text(encoding="utf-8")
            text = text.replace("[INCODA-END]", "[INCODA-STOP]")
            incoda.write_text(text, encoding="utf-8")

        errs, _summary = self.run_mutant(mutate)
        self.assertIn("final line must be [INCODA-END]", "\n".join(errs))


class TestTokenCeilingMutants(MutationEscapeBase):
    def test_exactly_at_token_ceiling_passes(self):
        # est_tokens boundary: (60000 + 3) // 4 == 15000, not greater.
        # A ">" flipped to ">=" mutant rejects this pack and dies here.
        with tempfile.TemporaryDirectory(prefix="incoda_ceiling_") as td:
            pack = build_valid_pack(
                pathlib.Path(td), target_len=TOKEN_CEILING * 4
            )
            raw = (pack / "INCODA.md").read_bytes()
            self.assertEqual(len(raw), TOKEN_CEILING * 4)
            self.assertEqual(
                INCODA.est_tokens(raw.decode("utf-8")), TOKEN_CEILING
            )
            errs, summary = INCODA.validate_pack(pack)
            self.assertEqual(errs, [])
            self.assertEqual(summary["tokens_est"], TOKEN_CEILING)

    def test_exceeding_token_ceiling_is_rejected(self):
        # Correctly compiled and hashed oversized pack: only the token
        # budget checks can fire, so a dropped or flipped ceiling
        # comparison is observable. (60004 + 3) // 4 == 15001 tokens.
        def mutate(pack):
            raw = (pack / "INCODA.md").read_bytes()
            self.assertEqual(len(raw), TOKEN_CEILING * 4 + 4)
            self.assertEqual(
                INCODA.est_tokens(raw.decode("utf-8")), TOKEN_CEILING + 1
            )

        errs, _summary = self.run_mutant(
            mutate, expect_valid_before=False, target_len=TOKEN_CEILING * 4 + 4
        )
        combined = "\n".join(errs)
        self.assertIn("exceeds global token ceiling", combined)
        self.assertIn("(15001 > 15000)", combined)
        self.assertIn("exceeds full budget (15001 > 15000)", combined)


if __name__ == "__main__":
    unittest.main()
