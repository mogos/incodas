"""Token budget unittest suite for compiled INCODA packs.

Self-contained: standard library only, no pytest, and no imports from
other test files. The estimator below reproduces tools/incodafab.py
verbatim:

    def est_tokens(text):
        return max(1, (len(text.encode("utf-8")) + 3) // 4)

Constants are read from the tool source with ast instead of being
assumed blindly: TOKEN_CEILING (15000 in the current source) and
TIER_CEILINGS (micro 2500, standard 8000, full 15000 in the current
source). Tier specific assertions run only when TIER_CEILINGS is
defined in the source; the global 15000 token ceiling from the task
objective is always asserted.

Manifest consistency mirrors validate_pack in the tool:

- actual_tokens_est, when present and non-zero, must equal the
  computed estimate for INCODA.md. The tool only maintains this
  field. A legacy est_tokens value of 0 appears in some manifests
  as an unset sentinel, so zero token fields are treated as unset
  rather than as a computed estimate of zero (the estimator never
  returns less than 1).
- token_budget, when present and non-zero, must not exceed the
  tier ceiling (when tier ceilings are defined) and the computed
  estimate must not exceed min(token_budget, tier ceiling), exactly
  as the validator computes declared_budget.
- Effective tier defaults to micro for schema mogos.incoda/1 and
  to full otherwise when the manifest tier field is absent.

Pack discovery mirrors discover_packs in the tool: top level
directories, skipping SKIP_DIRS and dot dirs, keeping dirs that
have INCODA.md or manifest.json.
"""

import ast
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"

GLOBAL_TOKEN_CEILING = 15000
EXPECTED_TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}


def est_tokens(text):
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def parse_source_constants():
    tree = ast.parse(TOOL.read_text(encoding="utf-8"), filename=str(TOOL))
    token_ceiling = None
    tier_ceilings = None
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if not isinstance(target, ast.Name):
                continue
            if target.id == "TOKEN_CEILING":
                try:
                    token_ceiling = ast.literal_eval(node.value)
                except Exception:
                    token_ceiling = None
            elif target.id == "TIER_CEILINGS":
                try:
                    tier_ceilings = ast.literal_eval(node.value)
                except Exception:
                    tier_ceilings = None
    return token_ceiling, tier_ceilings


def effective_tier(manifest):
    return str(
        manifest.get("tier")
        or ("micro" if manifest.get("schema") == "mogos.incoda/1" else "full")
    )


def discover_packs(root):
    packs = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "INCODA.md").exists() or (child / "manifest.json").exists():
            packs.append(child)
    return packs


def budget_violations(slug, text, manifest, tier_ceilings, token_ceiling=GLOBAL_TOKEN_CEILING):
    errs = []
    computed = est_tokens(text)
    if computed > token_ceiling:
        errs.append(f"{slug}: tokens {computed} exceeds global ceiling {token_ceiling}")
    if tier_ceilings is not None:
        tier = effective_tier(manifest)
        if tier not in tier_ceilings:
            errs.append(f"{slug}: unknown tier '{tier}'")
        else:
            tier_cap = tier_ceilings[tier]
            declared_budget = int(manifest.get("token_budget") or tier_cap)
            if declared_budget > tier_cap:
                errs.append(
                    f"{slug}: token_budget ({declared_budget}) exceeds tier "
                    f"'{tier}' ceiling ({tier_cap})"
                )
            if computed > min(declared_budget, tier_cap):
                errs.append(
                    f"{slug}: tokens {computed} exceeds {tier} budget "
                    f"({min(declared_budget, tier_cap)})"
                )
    elif manifest.get("token_budget"):
        if computed > int(manifest["token_budget"]):
            errs.append(
                f"{slug}: tokens {computed} exceeds declared token_budget "
                f"({manifest['token_budget']})"
            )
    for key, value in manifest.items():
        if "token" not in key.lower() or key == "token_budget":
            continue
        if value is None:
            continue
        if not isinstance(value, int) or isinstance(value, bool):
            errs.append(f"{slug}: manifest token field {key}={value!r} is not an int")
        elif value == 0:
            continue
        elif value != computed:
            errs.append(f"{slug}: manifest {key}={value} != computed tokens {computed}")
    return errs


def build_fixture_mirror(tmp_root, slug, padding_len):
    """Create a copy of the real tool plus one fixture pack in tmp_root.

    padding_len controls the filler length inside INCODA.md, so the
    same builder produces a valid under-budget control pack and an
    over-budget fixture pack.
    """
    tier = "full"
    header = (
        f"[INCODA-PREFIX: {slug} | v1.0.0 | tier={tier} | "
        "IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
    )
    text = header + "\n" + ("x" * padding_len) + "\n[INCODA-END]\n"
    raw = text.encode("utf-8")
    pack = tmp_root / slug
    (pack / "bench").mkdir(parents=True)
    (pack / "INCODA.md").write_bytes(raw)
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Fixture Pack",
        "version": "1.0.0",
        "tier": tier,
        "token_budget": TIER_CEILINGS_FALLBACK[tier],
        "actual_tokens_est": est_tokens(text),
        "byte0_sha256": hashlib.sha256(raw).hexdigest(),
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    dev_tasks = [
        {"id": "fixture-dev-01", "prompt": "Add two integers in python.", "oracle_kind": "python_exec"},
        {"id": "fixture-dev-02", "prompt": "Multiply two integers in python.", "oracle_kind": "python_exec"},
    ]
    unseen_tasks = [
        {"id": "fixture-unseen-01", "prompt": "Reverse a short string in python.", "oracle_kind": "python_exec"},
        {"id": "fixture-unseen-02", "prompt": "Count vowels in a word in python.", "oracle_kind": "python_exec"},
    ]
    (pack / "bench" / "dev.jsonl").write_text(
        "".join(json.dumps(t) + "\n" for t in dev_tasks), encoding="utf-8"
    )
    (pack / "bench" / "unseen.jsonl").write_text(
        "".join(json.dumps(t) + "\n" for t in unseen_tasks), encoding="utf-8"
    )
    tools_dir = tmp_root / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(TOOL, tools_dir / "incodafab.py")
    return pack, manifest, text


TIER_CEILINGS_FALLBACK = dict(EXPECTED_TIER_CEILINGS)


def run_mirror_validate(tmp_root):
    tool = tmp_root / "tools" / "incodafab.py"
    return subprocess.run(
        [sys.executable, str(tool), "validate", "--min-packs", "1"],
        cwd=str(tmp_root),
        capture_output=True,
        text=True,
        timeout=60,
    )


class TestEstTokensFormula(unittest.TestCase):
    def test_empty_and_short_texts(self):
        self.assertEqual(est_tokens(""), 1)
        self.assertEqual(est_tokens("a"), 1)
        self.assertEqual(est_tokens("abcd"), 1)
        self.assertEqual(est_tokens("abcde"), 2)
        self.assertEqual(est_tokens("abcdefgh"), 2)
        self.assertEqual(est_tokens("abcdefghi"), 3)

    def test_counts_utf8_bytes_not_characters(self):
        two_byte = chr(0xE9)
        self.assertEqual(len(two_byte.encode("utf-8")), 2)
        self.assertEqual(est_tokens(two_byte * 2), 1)
        self.assertEqual(est_tokens(two_byte * 4), 2)
        three_byte = chr(0x20AC)
        self.assertEqual(len(three_byte.encode("utf-8")), 3)
        self.assertEqual(est_tokens(three_byte * 4), 3)

    def test_ceiling_boundary(self):
        self.assertEqual(est_tokens("x" * 60000), 15000)
        self.assertEqual(est_tokens("x" * 60000), GLOBAL_TOKEN_CEILING)
        self.assertEqual(est_tokens("x" * 60001), 15001)
        self.assertGreater(est_tokens("x" * 60001), GLOBAL_TOKEN_CEILING)

    def test_deterministic(self):
        text = "deterministic fixture text " * 100
        self.assertEqual(est_tokens(text), est_tokens(text))

    def test_source_contains_exact_formula(self):
        source = TOOL.read_text(encoding="utf-8")
        self.assertIn('max(1, (len(text.encode("utf-8")) + 3) // 4)', source)


class TestSourceConstants(unittest.TestCase):
    def test_tool_exists(self):
        self.assertTrue(TOOL.is_file(), f"missing tool: {TOOL}")

    def test_token_ceiling_in_source_is_15000(self):
        token_ceiling, _tier = parse_source_constants()
        self.assertEqual(token_ceiling, GLOBAL_TOKEN_CEILING)

    def test_tier_ceilings_checked_only_if_defined_in_source(self):
        _token_ceiling, tier_ceilings = parse_source_constants()
        if tier_ceilings is None:
            self.skipTest("TIER_CEILINGS not defined in source; tier checks skipped")
        self.assertEqual(tier_ceilings, EXPECTED_TIER_CEILINGS)

    def test_own_source_has_no_em_dash(self):
        own = pathlib.Path(__file__).read_bytes().decode("utf-8")
        self.assertNotIn(chr(0x2014), own)


class TestRealPackBudgets(unittest.TestCase):
    def setUp(self):
        self.token_ceiling, self.tier_ceilings = parse_source_constants()
        if self.token_ceiling is None:
            self.token_ceiling = GLOBAL_TOKEN_CEILING
        self.packs = discover_packs(ROOT)

    def test_at_least_27_packs_discovered(self):
        slugs = [p.name for p in self.packs]
        self.assertGreaterEqual(len(self.packs), 27, f"packs found: {slugs}")

    def test_every_pack_token_budget_clean(self):
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                incoda = pack / "INCODA.md"
                self.assertTrue(incoda.is_file(), f"{pack.name}: missing INCODA.md")
                if not incoda.is_file():
                    continue
                manifest_path = pack / "manifest.json"
                self.assertTrue(
                    manifest_path.is_file(), f"{pack.name}: missing manifest.json"
                )
                if not manifest_path.is_file():
                    continue
                text = incoda.read_bytes().decode("utf-8", errors="strict")
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                computed = est_tokens(text)
                self.assertLessEqual(
                    computed,
                    GLOBAL_TOKEN_CEILING,
                    f"{pack.name}: {computed} tokens exceeds 15000",
                )
                self.assertLessEqual(
                    computed,
                    self.token_ceiling,
                    f"{pack.name}: {computed} tokens exceeds source ceiling",
                )
                violations = budget_violations(
                    pack.name, text, manifest, self.tier_ceilings, self.token_ceiling
                )
                self.assertEqual(violations, [], f"{pack.name}: {violations}")

    def test_manifest_token_fields_consistent_where_present(self):
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                incoda = pack / "INCODA.md"
                manifest_path = pack / "manifest.json"
                if not incoda.is_file() or not manifest_path.is_file():
                    continue
                text = incoda.read_bytes().decode("utf-8", errors="strict")
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                computed = est_tokens(text)
                if manifest.get("actual_tokens_est") is not None:
                    self.assertEqual(
                        manifest["actual_tokens_est"],
                        computed,
                        f"{pack.name}: actual_tokens_est mismatch",
                    )
                if manifest.get("token_budget"):
                    self.assertGreaterEqual(
                        int(manifest["token_budget"]),
                        computed,
                        f"{pack.name}: token_budget below computed tokens",
                    )
                for key, value in manifest.items():
                    if "token" not in key.lower():
                        continue
                    if key in ("actual_tokens_est", "token_budget"):
                        continue
                    if value is None or value == 0:
                        continue
                    self.assertEqual(
                        value,
                        computed,
                        f"{pack.name}: manifest {key}={value!r} != computed {computed}",
                    )

    def test_tier_limits_only_if_defined_in_source(self):
        if self.tier_ceilings is None:
            self.skipTest("TIER_CEILINGS not defined in source; tier checks skipped")
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                manifest_path = pack / "manifest.json"
                if not manifest_path.is_file():
                    continue
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                tier = effective_tier(manifest)
                self.assertIn(
                    tier,
                    self.tier_ceilings,
                    f"{pack.name}: tier '{tier}' not in source TIER_CEILINGS",
                )
                tier_cap = self.tier_ceilings[tier]
                if manifest.get("token_budget"):
                    self.assertLessEqual(
                        int(manifest["token_budget"]),
                        tier_cap,
                        f"{pack.name}: token_budget exceeds tier ceiling",
                    )
                incoda = pack / "INCODA.md"
                if incoda.is_file():
                    text = incoda.read_bytes().decode("utf-8", errors="strict")
                    self.assertLessEqual(
                        est_tokens(text),
                        tier_cap,
                        f"{pack.name}: tokens exceed tier '{tier}' ceiling {tier_cap}",
                    )


class TestBudgetViolationsHelper(unittest.TestCase):
    def test_over_global_ceiling_flagged(self):
        manifest = {"schema": "mogos.incoda/2.1", "tier": "full", "token_budget": 15000}
        violations = budget_violations(
            "fixture", "x" * 60001, manifest, dict(EXPECTED_TIER_CEILINGS)
        )
        self.assertTrue(any("global ceiling" in v for v in violations), violations)

    def test_exactly_at_ceiling_clean_on_global(self):
        manifest = {"schema": "mogos.incoda/2.1", "tier": "full", "token_budget": 15000}
        violations = budget_violations(
            "fixture", "x" * 60000, manifest, dict(EXPECTED_TIER_CEILINGS)
        )
        self.assertEqual(violations, [])

    def test_tier_budget_flagged_below_global_ceiling(self):
        manifest = {
            "schema": "mogos.incoda/2.1",
            "tier": "standard",
            "token_budget": 8000,
        }
        text = "x" * 40000
        self.assertEqual(est_tokens(text), 10000)
        violations = budget_violations(
            "fixture", text, manifest, dict(EXPECTED_TIER_CEILINGS)
        )
        self.assertTrue(any("standard budget" in v for v in violations), violations)
        self.assertFalse(any("global ceiling" in v for v in violations), violations)

    def test_tier_checks_skipped_when_tier_ceilings_undefined(self):
        manifest = {"schema": "mogos.incoda/2.1", "tier": "standard"}
        violations = budget_violations("fixture", "x" * 40000, manifest, None)
        self.assertEqual(violations, [])

    def test_inconsistent_actual_tokens_est_flagged(self):
        manifest = {
            "schema": "mogos.incoda/2.1",
            "tier": "full",
            "actual_tokens_est": 9999,
        }
        violations = budget_violations(
            "fixture", "hello world", manifest, dict(EXPECTED_TIER_CEILINGS)
        )
        self.assertTrue(any("actual_tokens_est" in v for v in violations), violations)

    def test_zero_token_field_treated_as_unset_sentinel(self):
        manifest = {
            "schema": "mogos.incoda/2.1",
            "tier": "full",
            "est_tokens": 0,
            "actual_tokens_est": est_tokens("hello world"),
        }
        violations = budget_violations(
            "fixture", "hello world", manifest, dict(EXPECTED_TIER_CEILINGS)
        )
        self.assertEqual(violations, [])


class TestOverBudgetFixtureMirror(unittest.TestCase):
    def test_under_budget_control_mirror_passes_validator(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = pathlib.Path(tmp)
            _pack, _manifest, text = build_fixture_mirror(
                tmp_root, "fixture-underbudget", padding_len=400
            )
            self.assertLessEqual(est_tokens(text), GLOBAL_TOKEN_CEILING)
            result = run_mirror_validate(tmp_root)
            self.assertEqual(
                result.returncode,
                0,
                f"stdout={result.stdout!r} stderr={result.stderr!r}",
            )

    def test_over_budget_fixture_flagged_by_helper_and_validator(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = pathlib.Path(tmp)
            _pack, manifest, text = build_fixture_mirror(
                tmp_root, "fixture-overbudget", padding_len=60100
            )
            computed = est_tokens(text)
            self.assertGreater(computed, GLOBAL_TOKEN_CEILING)
            violations = budget_violations(
                "fixture-overbudget", text, manifest, dict(EXPECTED_TIER_CEILINGS)
            )
            self.assertTrue(
                any("global ceiling" in v for v in violations), violations
            )
            result = run_mirror_validate(tmp_root)
            self.assertNotEqual(result.returncode, 0, result.stdout)
            combined = result.stdout + result.stderr
            self.assertIn("fixture-overbudget", combined)
            self.assertIn("exceeds", combined)
            self.assertIn("15000", combined)


if __name__ == "__main__":
    unittest.main()
