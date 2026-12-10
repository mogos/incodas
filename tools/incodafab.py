#!/usr/bin/env python3
"""IncodaFab v2.1: Mechanical Validator, 5-Layer CachePack Compiler, Paired A/B Evaluator & Hill-Climber.

Implements Carbon High audit fixes (docs/audits/carbon-high-audit-v2.md):
- Repo-relative default --root (works identically inside mogos/incodas or superrepo).
- Byte-level prefix determinism checks (UTF-8, LF-only, no BOM, NFC, single trailing newline, zero em dashes).
- 5-layer recompile parity check (INCODA.md must equal canonical recompile of layers/*.md).
- Extended cache-busting detection (ISO dates/timestamps, UUIDs, /data/, /home/, hostnames).
- Unseen holdout leakage scan & supported oracle_kind validation.
- Exact stdout matching + multi-input vector support (no substring gaming).
- Gateway infra-error separation (never counts outages as 0% model failures).
- Separate per-split receipts (EVAL-RECEIPT-dev.json / EVAL-RECEIPT-unseen.json) with R-06/R-07 provenance + Wilson CI.
- Dual-split promotion & ceiling-task detection (baseline==100% never promotes to verified).
- interface_ux_oracle for end-to-end interface UX, S1-S14 anti-slop, Designess, and star-unified verification.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import math
import os
import pathlib
import re
import secrets
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request

def _default_scratch_tmp_dir() -> str:
    candidate = "/data/tmp"
    if os.path.isdir(candidate) and os.access(candidate, os.W_OK | os.X_OK):
        return candidate
    return tempfile.gettempdir()


SCRATCH_TMP_DIR = _default_scratch_tmp_dir()

DEFAULT_ROOT = str(pathlib.Path(__file__).resolve().parent.parent)
GATEWAY_BASE = os.environ.get("EMBERFAB_GATEWAY_BASE", "http://127.0.0.1:18420")
MODEL_ID = "meta-muse/muse-ember-1.1"
ALLOWED_REASONING = ("high", "xhigh", "max")
UNIC_BIN = os.environ.get("EMBERFAB_UNIC_BIN", "/home/fleet/.local/bin/unic")
OM_BIN = os.environ.get("EMBERFAB_OM_BIN", "/home/fleet/.local/bin/om")
BUN_BIN = os.environ.get("EMBERFAB_BUN_BIN", "/home/fleet/.local/bin/bun")
PYTHON_BIN = os.environ.get("EMBERFAB_PYTHON_BIN") or (
    "/home/fleet/.local/bin/python3" if os.path.exists("/home/fleet/.local/bin/python3") else sys.executable
)
DESIGN_GUARD_SH = os.environ.get(
    "EMBERFAB_DESIGN_GUARD",
    "/data/.worktrees/universe-wo-mogos-01721-r3-main-full/11-COLLECTIVE/collective-shell/immune/fences/star-unified-design-guard.sh",
)

SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}
_SKIP_DIRS_CASEFOLD = frozenset(d.casefold() for d in SKIP_DIRS)
STAR_PREFIX_CEILING = 1500
TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
TOKEN_CEILING = 15000
REQUIRED_5_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)
SUPPORTED_ORACLES = {
    "unic_parity",
    "unic_check",
    "om_check",
    "python_exec",
    "bun_exec",
    "html_design_guard",
    "interface_ux_oracle",
    "repo_tree_hygiene",
    "doc_adr_oracle",
    "structured_spec_oracle",
    "json_schema",
    "grader_discriminative",
    "prose_ai_check_oracle",
}
FORBIDDEN_DYNAMIC_RE = re.compile(
    r"\b20\d{2}-\d{2}-\d{2}(?:T\d{2}:\d{2})?"
    r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
    r"|/data/\.worktrees/|/data/tmp/|/home/[a-zA-Z0-9._-]+/"
    r"|\bomo-nl-\d\b",
    re.I,
)

HOME_USER_LEAK_RE = re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+/")
EM_DASH_UTF8 = b"\xe2\x80\x94"
GENERIC_LEAK_RE = re.compile(
    r"/data/\.worktrees/[^\s\"'<>`)\]]*"
    r"|/data/tmp/[^\s\"'<>`)\]]*"
    r"|/(?:home|Users)/[A-Za-z0-9._-]+(?:/[^\s\"'<>`)\]]*)?"
    r"|/root/[^\s\"'<>`)\]]*"
)


def _find_host_specific_leaks(text: str, workspace_roots=()) -> list[str]:
    """Return host-specific leaked path tokens found in text.

    Flags the actual workspace root (and the tool default root), a
    ``/root/`` path, the real home directory, and ``/home/<user>/``
    (or ``/Users/<user>/``) paths. Bare documented tokens such as a
    backticked ``/root`` or ``/home`` with no trailing user segment,
    and documented ``/data/tmp`` scratch examples, are deliberately
    not flagged: those forms appear as legitimate prose in valid packs.
    """
    leaks: list[str] = []

    def _add(token: str) -> None:
        if token and token not in leaks:
            leaks.append(token)

    candidates: list[str] = []
    for cand in workspace_roots:
        try:
            candidates.append(str(pathlib.Path(cand).resolve()))
        except Exception:
            candidates.append(str(cand))
    try:
        candidates.append(str(pathlib.Path(DEFAULT_ROOT).resolve()))
    except Exception:
        pass
    for cand in dict.fromkeys(candidates):
        if not cand or cand == "/":
            continue
        if f"{cand}/" in text:
            _add(f"{cand}/")
        elif len(cand) >= 8 and re.search(
            r"(?<![A-Za-z0-9._/-])" + re.escape(cand) + r"(?![A-Za-z0-9._/-])", text
        ):
            _add(cand)

    homes: list[str] = []
    env_home = os.environ.get("HOME") or ""
    if env_home:
        homes.append(env_home)
    try:
        homes.append(str(pathlib.Path.home()))
    except Exception:
        pass
    for home in dict.fromkeys(homes):
        if not home or home == "/":
            continue
        if f"{home}/" in text:
            _add(f"{home}/")
        elif len(home) >= 8 and re.search(
            r"(?<![A-Za-z0-9._/-])" + re.escape(home) + r"(?![A-Za-z0-9._/-])", text
        ):
            _add(home)

    if "/root/" in text:
        _add("/root/")
    m_home = HOME_USER_LEAK_RE.search(text)
    if m_home:
        _add(m_home.group(0))
    for m_gen in GENERIC_LEAK_RE.finditer(text):
        _add(m_gen.group(0))
    return leaks


class InfraError(RuntimeError):
    """Raised on gateway/network/HTTP failure so outages never score as 0% model failures."""


def uuidv7_hex() -> str:
    ms = int(time.time() * 1000) & ((1 << 48) - 1)
    u = (ms << 80) | (0x7 << 76) | (secrets.randbits(12) << 64) | (0x2 << 62) | secrets.randbits(62)
    return f"{u:032x}"


def utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(p: pathlib.Path) -> str:
    return sha256_bytes(p.read_bytes())


def est_tokens(text: str) -> int:
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def wilson_ci_95(passed: int, total: int) -> tuple[float, float]:
    if total <= 0:
        return 0.0, 0.0
    z = 1.959963984540054
    p = passed / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return round(max(0.0, (center - half) * 100.0), 2), round(min(100.0, (center + half) * 100.0), 2)


def _resolve_pack_dir(root: pathlib.Path, slug) -> tuple[pathlib.Path | None, str | None]:
    """Resolve ``root / slug`` as a direct child, rejecting escapes.

    Returns ``(pack_dir, None)`` on success or ``(None, message)`` when
    the slug is empty, is an absolute path, names a nested path, or
    resolves (via ``..`` or symlinks) outside ``root``. A slug that is
    a symlink to a directory under a different top-level name is also
    rejected: the resolved name must match the slug, so pack identity
    stays tied to its directory name. Non-string slugs are rejected
    without leaking a TypeError from pathlib.
    """
    if not isinstance(slug, str) or not slug.strip():
        return None, f"invalid slug {slug!r}: slug must be a non-empty directory name"
    if pathlib.PurePath(slug).is_absolute() or "/" in slug or "\\" in slug:
        return None, f"invalid slug '{slug}': slug must be a single directory name under --root"
    try:
        root_resolved = pathlib.Path(root).expanduser().resolve()
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        return None, f"invalid root '{root}': {exc}"
    candidate = root_resolved / slug
    try:
        resolved = candidate.resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        return None, f"invalid slug '{slug}': {exc}"
    if resolved.parent != root_resolved or resolved.name != slug:
        return None, f"invalid slug '{slug}': slug escapes --root or resolves outside it"
    return resolved, None


def discover_packs(root: pathlib.Path) -> list[pathlib.Path]:
    """Discover pack dirs under root in deterministic sorted order.

    Only manifest-bearing top-level directories count as packs. A
    directory with INCODA.md but no manifest.json is malformed input,
    not a pack, so it is excluded here and surfaced only when named
    directly (validate_pack reports the missing manifest). Missing
    or non-directory roots yield an empty list instead of leaking
    an OS error; the caller decides the appropriate failure. Str or
    PathLike roots are accepted; any other type yields an empty
    list, never a leaked AttributeError. Symlinked children whose
    target resolves outside ``root`` (or to a different name) are
    excluded, so discovery cannot escape the tree; skip-list and
    dot-directory matching is case-insensitive for the listed names.
    """
    packs: list[pathlib.Path] = []
    try:
        root_p = pathlib.Path(root)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return packs
    try:
        children = sorted(root_p.iterdir(), key=lambda p: (p.name.casefold(), p.name))
    except (OSError, ValueError, AttributeError):
        return packs
    try:
        root_resolved = root_p.resolve()
    except (OSError, RuntimeError, ValueError):
        root_resolved = root_p
    for child in children:
        try:
            if not child.is_dir() or child.name.casefold() in _SKIP_DIRS_CASEFOLD or child.name.startswith("."):
                continue
            if child.is_symlink():
                try:
                    resolved = child.resolve()
                except (OSError, RuntimeError, ValueError):
                    continue
                if resolved.parent != root_resolved or resolved.name != child.name:
                    continue
            if (child / "manifest.json").is_file():
                packs.append(child)
        except OSError:
            continue
    return packs


def compile_layers_bytes(pack_dir: pathlib.Path, man: dict) -> tuple[bytes, list[str]]:
    if not isinstance(man, dict):
        raise TypeError("manifest must be a dict")
    layers_dir = pack_dir / "layers"
    layer_files = sorted(
        (p for p in layers_dir.glob("*.md") if p.is_file()),
        key=lambda p: (p.name, str(p)),
    )
    names = [p.name for p in layer_files]
    slug = pack_dir.name
    ver = str(man.get("version") or "2.0.0")
    tier = str(man.get("tier") or "full")
    parts = [f"[INCODA-PREFIX: {slug} | v{ver} | tier={tier} | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"]
    for lf in layer_files:
        txt = unicodedata.normalize("NFC", lf.read_text(encoding="utf-8").replace("\r\n", "\n")).strip()
        parts.append(f"\n<!-- LAYER: {lf.name} -->\n{txt}")
    parts.append("\n[INCODA-END]")
    compiled = ("\n".join(parts).rstrip("\n") + "\n").encode("utf-8")
    return compiled, names


def validate_pack(pack_dir: pathlib.Path, fix_hashes: bool = False) -> tuple[list[str], dict]:
    errs: list[str] = []
    try:
        pack_dir = pathlib.Path(pack_dir)
    except Exception as exc:
        return [f"invalid pack path: {exc}"], {}
    slug = pack_dir.name or str(pack_dir)
    incoda_p = pack_dir / "INCODA.md"
    man_p = pack_dir / "manifest.json"
    dev_p = pack_dir / "bench/dev.jsonl"
    unseen_p = pack_dir / "bench/unseen.jsonl"
    layers_dir = pack_dir / "layers"

    def _report_missing_name() -> str:
        return slug

    try:
        _incoda_is_file = incoda_p.is_file()
    except OSError:
        _incoda_is_file = False
    if not _incoda_is_file:
        errs.append(f"{_report_missing_name()}: missing INCODA.md")
        return errs, {}
    try:
        _man_is_file = man_p.is_file()
    except OSError:
        _man_is_file = False
    if not _man_is_file:
        errs.append(f"{_report_missing_name()}: missing manifest.json")
        return errs, {}

    try:
        raw_bytes = incoda_p.read_bytes()
    except OSError as exc:
        errs.append(f"{slug}: INCODA.md unreadable ({exc})")
        return errs, {}
    _incoda_utf8_ok = True
    try:
        raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        _incoda_utf8_ok = False
        errs.append(f"{slug}: INCODA.md is not valid UTF-8")
    if EM_DASH_UTF8 in raw_bytes:
        errs.append(f"{slug}: U+2014 em dash inside INCODA.md (raw bytes)")
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        errs.append(f"{slug}: UTF-8 BOM forbidden in INCODA.md")
    if b"\r" in raw_bytes:
        errs.append(f"{slug}: CRLF/CR forbidden in INCODA.md (LF only)")
    if not raw_bytes.endswith(b"\n") or raw_bytes.endswith(b"\n\n"):
        if fix_hashes:
            try:
                raw_bytes = raw_bytes.replace(b"\r\n", b"\n").replace(b"\r", b"\n").rstrip(b"\n") + b"\n"
                incoda_p.write_bytes(raw_bytes)
            except OSError as exc:
                errs.append(f"{slug}: INCODA.md unreadable ({exc})")
                return errs, {}
        else:
            errs.append(f"{slug}: INCODA.md must end with exactly one trailing LF")

    if not _incoda_utf8_ok:
        return errs, {}
    try:
        text = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        errs.append(f"{slug}: INCODA.md is not valid UTF-8")
        return errs, {}
    if unicodedata.normalize("NFC", text) != text:
        errs.append(f"{slug}: INCODA.md is not NFC normalized")
    lines = text.splitlines()
    tok_est = est_tokens(text)
    actual_sha = sha256_bytes(raw_bytes)

    if "\u2014" in text:
        errs.append(f"{slug}: U+2014 em dash inside INCODA.md")
    # Host-specific leaked paths: actual workspace root, /root/, home paths.
    # The FORBIDDEN_DYNAMIC_RE below additionally bans /data/tmp/ in INCODA.md;
    # documented /data/tmp prose is only tolerated in layers/bench/manifest
    # surfaces checked here, never as a workspace-root or /root/ leak.
    try:
        _ws_roots = [pack_dir.resolve().parent]
    except (OSError, RuntimeError, ValueError):
        _ws_roots = [pack_dir.parent]
    try:
        _ws_roots.append(pathlib.Path(DEFAULT_ROOT).resolve())
    except Exception:
        pass
    for _leak in _find_host_specific_leaks(text, _ws_roots):
        errs.append(f"{slug}: host-specific leaked path in INCODA.md ({_leak})")
    if not lines or not lines[0].startswith("[INCODA-PREFIX:"):
        errs.append(f"{slug}: INCODA.md line 1 must start with [INCODA-PREFIX:")
    if not lines or lines[-1].strip() != "[INCODA-END]":
        errs.append(f"{slug}: INCODA.md final line must be [INCODA-END]")
    if lines and not lines[0].startswith(f"[INCODA-PREFIX: {slug}"):
        errs.append(f"{slug}: INCODA.md header slug mismatch (expected [INCODA-PREFIX: {slug})")
    if tok_est > TOKEN_CEILING:
        errs.append(f"{slug}: INCODA.md exceeds global token ceiling ({tok_est} > {TOKEN_CEILING})")
    m_dyn = FORBIDDEN_DYNAMIC_RE.search(text)
    if m_dyn:
        errs.append(f"{slug}: dynamic cache-busting token in INCODA.md ({m_dyn.group(0)})")

    try:
        man_bytes = man_p.read_bytes()
    except OSError as exc:
        errs.append(f"{slug}: manifest.json unreadable ({exc})")
        return errs, {}
    if EM_DASH_UTF8 in man_bytes:
        errs.append(f"{slug}: U+2014 em dash inside manifest.json (raw bytes)")
    try:
        man_raw = man_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as e:
        errs.append(f"{slug}: manifest.json is not valid UTF-8 ({e})")
        return errs, {}
    if "\u2014" in man_raw:
        errs.append(f"{slug}: U+2014 em dash inside manifest.json")
    for _leak in _find_host_specific_leaks(man_raw, _ws_roots):
        errs.append(f"{slug}: host-specific leaked path in manifest.json ({_leak})")
    try:
        man = json.loads(man_raw)
    except Exception as e:
        errs.append(f"{slug}: invalid manifest.json ({e})")
        return errs, {}
    if not isinstance(man, dict):
        errs.append(f"{slug}: manifest.json must be a JSON object")
        return errs, {}

    if man.get("schema") not in ("mogos.incoda/1", "mogos.incoda/2", "mogos.incoda/2.1"):
        errs.append(f"{slug}: manifest schema must be mogos.incoda/1, /2, or /2.1")
    # Tier: only a str field participates; a missing or empty tier
    # defaults (micro for schema /1, full otherwise). Non-strings and
    # bool are treated as unknown rather than stringified.
    _raw_tier = man.get("tier")
    if type(_raw_tier) is str and _raw_tier:
        tier = _raw_tier
    elif _raw_tier in (None, ""):
        tier = "micro" if man.get("schema") == "mogos.incoda/1" else "full"
    else:
        tier = ""
    if tier not in TIER_CEILINGS:
        errs.append(f"{slug}: unknown tier '{tier}'")
    tier_cap = TIER_CEILINGS.get(tier, TOKEN_CEILING)
    # Declared budget: bool is never an int. A present non-int or
    # negative budget is rejected explicitly; a missing, null, or
    # zero budget defaults to the tier cap (pinned behavior).
    _raw_budget = man.get("token_budget")
    _budget_invalid = False
    if _raw_budget is None or (type(_raw_budget) is int and _raw_budget == 0):
        declared_budget = tier_cap
    elif type(_raw_budget) is int:
        declared_budget = _raw_budget
        if _raw_budget < 0:
            _budget_invalid = True
            declared_budget = tier_cap
            errs.append(f"{slug}: token_budget must be a positive int ({_raw_budget!r})")
    elif type(_raw_budget) is float and _raw_budget.is_integer() and 0 < _raw_budget <= TOKEN_CEILING:
        declared_budget = int(_raw_budget)
    else:
        _budget_invalid = True
        declared_budget = tier_cap
        errs.append(f"{slug}: token_budget must be a positive int ({_raw_budget!r})")
    if declared_budget > tier_cap and not _budget_invalid:
        errs.append(f"{slug}: token_budget ({declared_budget}) exceeds tier '{tier}' ceiling ({tier_cap})")
    if tok_est > min(declared_budget, tier_cap):
        errs.append(f"{slug}: INCODA.md exceeds {tier} budget ({tok_est} > {min(declared_budget, tier_cap)})")
    # actual_tokens_est, when present, must be an int equal to the estimate.
    if "actual_tokens_est" in man and man.get("actual_tokens_est") is not None and not fix_hashes:
        _ate = man.get("actual_tokens_est")
        if type(_ate) is not int or _ate != tok_est:
            errs.append(f"{slug}: actual_tokens_est mismatch (manifest={_ate!r}, actual={tok_est})")
    if man.get("slug") != slug:
        errs.append(f"{slug}: manifest slug '{man.get('slug')}' != dir '{slug}'")
    if man.get("visibility") != "open_cleanroom":
        errs.append(f"{slug}: visibility must be open_cleanroom")
    if man.get("license") not in ("Apache-2.0", "MIT"):
        errs.append(f"{slug}: license must be Apache-2.0 or MIT")

    # 5-layer compilation integrity check when layers/ exists.
    # Missing, extra, or unreadable layer files are errors, never
    # leaked exceptions. Layer order is exactly 00 to 04.
    layers_sha = None
    _has_layers = False
    try:
        _has_layers = layers_dir.is_dir()
    except OSError:
        _has_layers = False
    if _has_layers:
        try:
            _layer_paths = sorted(layers_dir.glob("*.md"))
        except OSError as exc:
            errs.append(f"{slug}: layers/ unreadable ({exc})")
            _layer_paths = []
        for lf in _layer_paths:
            try:
                if not lf.is_file():
                    continue
                ltxt = lf.read_text(encoding="utf-8")
            except UnicodeDecodeError as exc:
                errs.append(f"{slug}: layers/{lf.name} is not valid UTF-8 ({exc})")
                continue
            except OSError as exc:
                errs.append(f"{slug}: layers/{lf.name} unreadable ({exc})")
                continue
            if "\u2014" in ltxt:
                errs.append(f"{slug}: U+2014 em dash in layers/{lf.name}")
            for _leak in _find_host_specific_leaks(ltxt, _ws_roots):
                errs.append(f"{slug}: host-specific leaked path in layers/{lf.name} ({_leak})")
        try:
            compiled_bytes, layer_names = compile_layers_bytes(pack_dir, man)
        except (UnicodeDecodeError, UnicodeEncodeError, OSError, ValueError, TypeError) as exc:
            errs.append(f"{slug}: layers/ recompile failed ({exc})")
            compiled_bytes, layer_names = b"", []
        missing_req = [n for n in REQUIRED_5_LAYERS if n not in layer_names]
        if missing_req:
            errs.append(f"{slug}: layers/ missing required 5-layer files: {missing_req}")
        extra_layers = [n for n in layer_names if n not in REQUIRED_5_LAYERS]
        if extra_layers:
            errs.append(f"{slug}: layers/ has unexpected extra files: {extra_layers}")
        if list(layer_names) != list(REQUIRED_5_LAYERS) and set(layer_names) == set(REQUIRED_5_LAYERS):
            errs.append(f"{slug}: layers/ order must be exactly 00 to 04 ({layer_names})")
        if compiled_bytes:
            layers_sha = sha256_bytes(compiled_bytes)
            if compiled_bytes != raw_bytes:
                errs.append(f"{slug}: INCODA.md out of sync with layers/ (run incodafab.py pack --slug {slug})")

    if fix_hashes:
        changed = False
        if man.get("byte0_sha256") != actual_sha:
            man["byte0_sha256"] = actual_sha
            changed = True
        if layers_sha and man.get("layers_sha256") != layers_sha:
            man["layers_sha256"] = layers_sha
            changed = True
        if man.get("actual_tokens_est") != tok_est:
            man["actual_tokens_est"] = tok_est
            changed = True
        if changed:
            try:
                _new_man = json.dumps(man, indent=2) + "\n"
                if _new_man.encode("utf-8") != man_bytes:
                    man_p.write_text(_new_man, encoding="utf-8")
            except (OSError, UnicodeEncodeError, ValueError, TypeError) as exc:
                errs.append(f"{slug}: manifest.json fix-hashes write failed ({exc})")
    else:
        if man.get("byte0_sha256") != actual_sha:
            errs.append(f"{slug}: byte0_sha256 mismatch (manifest={man.get('byte0_sha256')}, actual={actual_sha})")
        if layers_sha and man.get("layers_sha256") and man.get("layers_sha256") != layers_sha:
            errs.append(f"{slug}: layers_sha256 mismatch")

    dev_n = 0
    unseen_n = 0
    low_incoda = text.lower()
    for lbl, bp in (("dev", dev_p), ("unseen", unseen_p)):
        try:
            _bp_is_file = bp.is_file()
        except OSError:
            _bp_is_file = False
        if not _bp_is_file:
            errs.append(f"{slug}: missing bench/{lbl}.jsonl")
            continue
        try:
            _bench_bytes = bp.read_bytes()
        except OSError as exc:
            errs.append(f"{slug}: bench/{lbl}.jsonl unreadable ({exc})")
            continue
        try:
            _bench_text = _bench_bytes.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            errs.append(f"{slug}: bench/{lbl}.jsonl is not valid UTF-8 ({exc})")
            continue
        if EM_DASH_UTF8 in _bench_bytes:
            errs.append(f"{slug}: U+2014 em dash in bench/{lbl}.jsonl (raw bytes)")
        seen_ids: set[str] = set()
        for idx, ln in enumerate(_bench_text.splitlines(), 1):
            if not ln.strip():
                continue
            if "\u2014" in ln:
                errs.append(f"{slug}: U+2014 em dash in bench/{lbl}.jsonl:{idx}")
            _bleaks = _find_host_specific_leaks(ln, _ws_roots)
            if _bleaks:
                errs.append(f"{slug}: host-specific leaked path in bench/{lbl}.jsonl:{idx} ({_bleaks[0]})")
            try:
                t = json.loads(ln)
            except Exception as e:
                errs.append(f"{slug}: bad JSON in bench/{lbl}.jsonl:{idx}: {e}")
                continue
            if not isinstance(t, dict):
                errs.append(f"{slug}: bench/{lbl}.jsonl:{idx} must be a JSON object")
                continue
            tid = str(t.get("id") or "")
            if not tid or tid in seen_ids:
                errs.append(f"{slug}: missing/dup id in bench/{lbl}.jsonl:{idx}")
            seen_ids.add(tid)
            okind = str(t.get("oracle_kind") or "")
            if not t.get("prompt") or not okind:
                errs.append(f"{slug}: missing prompt/oracle_kind in bench/{lbl}.jsonl:{idx}")
            elif okind not in SUPPORTED_ORACLES:
                errs.append(f"{slug}: unsupported oracle_kind '{okind}' in bench/{lbl}.jsonl:{idx}")
            # Unseen holdout leakage scan
            if lbl == "unseen":
                p_low = str(t.get("prompt") or "").strip().lower()
                if len(p_low) >= 48 and p_low[:48] in low_incoda:
                    errs.append(f"{slug}: unseen holdout prompt leaked into INCODA.md ({tid})")
        if lbl == "dev":
            dev_n = len(seen_ids)
        else:
            unseen_n = len(seen_ids)
        if len(seen_ids) < 2:
            errs.append(f"{slug}: bench/{lbl}.jsonl needs >=2 tasks (found {len(seen_ids)})")

    summary = {
        "slug": slug,
        "title": man.get("title", slug),
        "version": man.get("version", "1.0.0"),
        "schema": man.get("schema", "mogos.incoda/1"),
        "tier": tier,
        "has_layers": layers_dir.is_dir(),
        "domain": man.get("domain", ""),
        "oracle_kind": man.get("oracle_kind", ""),
        "tokens_est": tok_est,
        "byte0_sha256": actual_sha,
        "dev_tasks": dev_n,
        "unseen_tasks": unseen_n,
        "status": man.get("status", "candidate"),
        "metrics": man.get("metrics") or {},
        "used_by": man.get("used_by") or [],
    }
    return errs, summary


def cmd_validate(args: argparse.Namespace) -> int:
    all_errs: list[str] = []
    catalog_entries: list[dict] = []
    try:
        min_packs = int(getattr(args, "min_packs", 1))
    except (TypeError, ValueError):
        print(f"FAIL: --min-packs must be a non-negative int ({getattr(args, 'min_packs', None)!r})", file=sys.stderr)
        return 2
    if min_packs < 0:
        print(f"FAIL: --min-packs must be a non-negative int ({min_packs})", file=sys.stderr)
        return 2
    try:
        root = pathlib.Path(args.root).expanduser().resolve()
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        print(f"FAIL: invalid --root '{args.root}': {exc}", file=sys.stderr)
        return 2
    if not root.is_dir():
        print(f"FAIL: --root is not an existing directory: {root}", file=sys.stderr)
        return 2
    packs = discover_packs(root)

    if len(packs) < min_packs:
        all_errs.append(f"Found only {len(packs)} Incoda packs (< min {min_packs})")

    for p in packs:
        errs, summ = validate_pack(p, fix_hashes=args.fix_hashes)
        all_errs.extend(errs)
        if summ:
            catalog_entries.append(summ)

    catalog = {
        "schema": "mogos.incoda-catalog/2",
        "pack_count": len(catalog_entries),
        "packs": catalog_entries,
    }
    cat_path = root / "CATALOG.json"
    expected_cat = json.dumps(catalog, indent=2) + "\n"
    if args.fix_hashes and not all_errs:
        # Write only when the generated bytes differ, so a clean
        # --fix-hashes run is a byte and mtime no-op. On any error
        # (including duplicate slugs) no catalog write occurs at
        # all, so a failed run can never leave a partial or
        # freshly-timestamped catalog behind.
        try:
            _existing_cat = cat_path.read_bytes() if cat_path.is_file() else None
        except OSError as exc:
            all_errs.append(f"CATALOG.json unreadable ({exc})")
            _existing_cat = None
        if not all_errs and _existing_cat != expected_cat.encode("utf-8"):
            try:
                cat_path.write_text(expected_cat, encoding="utf-8")
            except (OSError, UnicodeEncodeError) as exc:
                all_errs.append(f"CATALOG.json write failed ({exc})")
    elif not args.fix_hashes and not cat_path.exists():
        try:
            cat_path.write_text(expected_cat, encoding="utf-8")
        except (OSError, UnicodeEncodeError) as exc:
            all_errs.append(f"CATALOG.json write failed ({exc})")
    elif args.check_catalog and not args.fix_hashes:
        try:
            _cat_text = cat_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            all_errs.append(f"CATALOG.json unreadable ({exc})")
        else:
            if _cat_text != expected_cat:
                all_errs.append("CATALOG.json is stale (run incodafab.py validate --fix-hashes)")

    if all_errs:
        for e in all_errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    layered = sum(1 for c in catalog_entries if c.get("has_layers"))
    print(f"VALIDATED {len(catalog_entries)} Incoda packs cleanly ({layered} 5-layer compiled, 0 errors, all <= {TOKEN_CEILING} tok)")
    return 0


def extract_code_block(text: str, preferred_langs: tuple[str, ...] = ()) -> str:
    blocks = re.findall(r"```([a-zA-Z0-9_.\-]*)\n(.*?)```", text, re.S)
    if blocks:
        for lang, code in blocks:
            if lang.lower() in preferred_langs:
                return code.strip()
        return blocks[0][1].strip()
    return text.strip()


def run_oracle(task: dict, response_text: str) -> tuple[bool, str]:
    kind = str(task.get("oracle_kind") or "")
    spec = task.get("oracle_spec") or {}

    if kind in ("unic_parity", "unic_check"):
        if not os.path.exists(UNIC_BIN):
            return False, f"deferred_remote_binary_missing:{UNIC_BIN}"
        code = extract_code_block(response_text, ("ts", "typescript", "uni.ts", "ss.ts", "starscript"))
        with tempfile.TemporaryDirectory(prefix="incoda_uni_", dir=SCRATCH_TMP_DIR) as td:
            fp = pathlib.Path(td) / "prog.uni.ts"
            fp.write_text(code + "\n", encoding="utf-8")
            if kind == "unic_check":
                proc = subprocess.run([UNIC_BIN, "check", str(fp)], capture_output=True, text=True, timeout=25)
                return proc.returncode == 0, (proc.stdout + proc.stderr)[-400:]

            # Multi-input exact equality support (prevents hardcoded single-input gaming)
            vectors = spec.get("inputs")
            if not isinstance(vectors, list) or not vectors:
                vectors = [{"input_json": spec.get("input_json", 7), "expected_stdout": spec.get("expected_stdout")}]
            last_comb = ""
            for idx, vec in enumerate(vectors):
                in_fp = pathlib.Path(td) / f"in_{idx}.json"
                in_fp.write_text(json.dumps(vec.get("input_json", 7)) + "\n", encoding="utf-8")
                proc = subprocess.run(
                    [UNIC_BIN, "test", "--all-targets", "--targets", "ts,c", "--input-file", str(in_fp), "--require-exit-zero", str(fp)],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                comb = proc.stdout + proc.stderr
                last_comb = comb
                if proc.returncode != 0 or "all-targets identical 1/1" not in comb:
                    return False, f"vec[{idx}] parity failed: {comb[-300:]}"
                exp = vec.get("expected_stdout")
                if exp is not None:
                    # Run via bun on compiled TS or unic run with exact line equality
                    r2 = subprocess.run([UNIC_BIN, "run", "--input", str(in_fp), str(fp)], capture_output=True, text=True, timeout=15)
                    if r2.returncode == 0:
                        actual_out = r2.stdout.strip()
                    else:
                        # Fallback to TS emit + bun run if unic run profile differs from unic test
                        ts_out = pathlib.Path(td) / "out.ts"
                        r_em = subprocess.run([UNIC_BIN, "compile", "--target", "ts", "-o", str(ts_out), str(fp)], capture_output=True, text=True, timeout=15)
                        if r_em.returncode != 0:
                            return False, f"vec[{idx}] unic run & compile failed: {r2.stderr[-200:]}"
                        runner = (
                            f'import {{ main }} from "./out.ts";\n'
                            f'const inp = {json.dumps(vec.get("input_json", 7))};\n'
                            f'console.log(String(main(inp)));\n'
                        )
                        (pathlib.Path(td) / "run_vec.ts").write_text(runner, encoding="utf-8")
                        r_bun = subprocess.run([BUN_BIN, "run", "run_vec.ts"], cwd=td, capture_output=True, text=True, timeout=10)
                        if r_bun.returncode != 0:
                            return False, f"vec[{idx}] bun exec failed: {r_bun.stderr[-200:]}"
                        actual_out = r_bun.stdout.strip()
                    if actual_out != str(exp).strip():
                        return False, f"vec[{idx}] exact stdout mismatch: got {actual_out!r}, want {str(exp).strip()!r}"
            return True, last_comb[-300:]

    if kind == "om_check":
        if not os.path.exists(OM_BIN):
            return False, f"deferred_remote_binary_missing:{OM_BIN}"
        code = extract_code_block(response_text, ("om", ""))
        with tempfile.TemporaryDirectory(prefix="incoda_om_", dir=SCRATCH_TMP_DIR) as td:
            fp = pathlib.Path(td) / "model.om"
            fp.write_text(code + "\n", encoding="utf-8")
            cmd = [OM_BIN, "check", str(fp), "--json"]
            if spec.get("with_twins"):
                cmd.insert(3, "--with-twins")
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
            comb = proc.stdout + proc.stderr
            ok = proc.returncode == 0 and ('"CLOSED"' in comb or '"verdict":"CLOSED"' in comb or '"verdict": "CLOSED"' in comb)
            if ok and spec.get("require_min_states"):
                try:
                    data = json.loads(proc.stdout)
                    st_n = int(data.get("states") or data.get("distinct_states") or 0)
                    if st_n < int(spec["require_min_states"]):
                        return False, f"too_few_states:{st_n}<{spec['require_min_states']}"
                except Exception:
                    pass
            return ok, comb[-400:]

    if kind == "python_exec":
        code = extract_code_block(response_text, ("python", "py"))
        test_code = str(spec.get("test_code") or "")
        with tempfile.TemporaryDirectory(prefix="incoda_py_", dir=SCRATCH_TMP_DIR) as td:
            p = pathlib.Path(td)
            (p / "solution.py").write_text(code + "\n", encoding="utf-8")
            (p / "test_eval.py").write_text(test_code + "\n", encoding="utf-8")
            proc = subprocess.run([PYTHON_BIN, "test_eval.py"], cwd=td, capture_output=True, text=True, timeout=10)
            return proc.returncode == 0, (proc.stdout + proc.stderr)[-400:]

    if kind == "bun_exec":
        if not os.path.exists(BUN_BIN):
            return False, f"deferred_remote_binary_missing:{BUN_BIN}"
        code = extract_code_block(response_text, ("ts", "typescript", "js"))
        test_code = str(spec.get("test_code") or "")
        with tempfile.TemporaryDirectory(prefix="incoda_bun_", dir=SCRATCH_TMP_DIR) as td:
            p = pathlib.Path(td)
            (p / "solution.ts").write_text(code + "\n", encoding="utf-8")
            (p / "test_eval.ts").write_text(test_code + "\n", encoding="utf-8")
            proc = subprocess.run([BUN_BIN, "run", "test_eval.ts"], cwd=td, capture_output=True, text=True, timeout=10)
            return proc.returncode == 0, (proc.stdout + proc.stderr)[-400:]

    if kind in ("html_design_guard", "interface_ux_oracle"):
        html = extract_code_block(response_text, ("html", ""))
        if not html or len(html) < 250:
            return False, "html_too_short"
        if "\u2014" in html:
            return False, "em_dash_present"
        low = html.lower()
        default_forbid = [
            "monospace", "ui-monospace", "dm mono", "jetbrains mono", "courier",
            "#000000", "#1d1814", "#251f1a", "<select", "mogosflame", "window.confirm",
            "alert(", "lorem ipsum", "john doe", "acme corp",
        ]
        for bad in spec.get("forbid_substrings") or default_forbid:
            if bad.lower() in low:
                return False, f"forbidden_token:{bad}"
        if re.search(r"font-family\s*:[^;{}]*\b(inter|space grotesk|roboto|arial|fraunces)\b", low):
            return False, "forbidden_font_family"
        if re.search(r"border-left\s*:\s*[3-9]px\s+solid", low):
            return False, "left_accent_rail_slop_S3"
        if re.search(r"\btitle\s*=\s*['\"]", html) and kind == "interface_ux_oracle":
            # Native title tooltips on controls are banned (UX-FAILURES #5 NATIVETITLE; use data-tip)
            if re.search(r"<(button|a|input|span)[^>]*\btitle\s*=", low):
                return False, "native_title_tooltip_banned_use_data_tip"

        req_tokens = spec.get("require_substrings") or ["data-theme", "instrument sans", "999px"]
        for req in req_tokens:
            if req.lower() not in low:
                return False, f"missing_token:{req}"

        if kind == "interface_ux_oracle":
            # Mechanical UX, Accessibility, Motion & S1-S14 Anti-Slop verification
            if "prefers-reduced-motion" not in low:
                return False, "missing_reduced_motion_fallback_S7"
            if "tabular-nums" not in low:
                return False, "missing_tabular_nums_S9"
            if re.search(r"transition\s*:[^;{}]*\b(width|height|left|top|flex-basis)\b", low):
                return False, "non_gpu_motion_property_S5"
            if spec.get("require_aria_busy") and 'aria-busy' not in low:
                return False, "missing_aria_busy_loading_S10"
            if spec.get("require_confirm_arming") and 'data-agent-confirm="required"' not in low:
                return False, "missing_data_agent_confirm_required_S12"
            if spec.get("require_keyboard") and not any(k in low for k in ("escape", "arrowright", "arrowdown", "keydown")):
                return False, "missing_keyboard_handler_S11"
            if spec.get("require_custom_tooltip") and "data-tip" not in low:
                return False, "missing_custom_data_tip_tooltip"
            if spec.get("forbid_debug_chrome"):
                for dbg in ("simulate error", "next phrase", "tick 1", "+10%", "reset view"):
                    if dbg in low:
                        return False, f"debug_chrome_in_widget_S1:{dbg}"
            if spec.get("require_states"):
                for st in spec["require_states"]:
                    if st.lower() not in low:
                        return False, f"missing_ux_state:{st}"
            if spec.get("max_primary_ctas"):
                # Count primary CTA class/color occurrences in markup (exclude CSS definitions)
                body_m = re.search(r"<body[^>]*>(.*)</body>", html, re.S | re.I)
                body_html = body_m.group(1) if body_m else html
                prim_n = len(re.findall(r'class\s*=\s*["\'][^"\']*\b(?:sl-cta(?!\s*--)|btn-primary|primary-cta)\b', body_html))
                if prim_n > int(spec["max_primary_ctas"]):
                    return False, f"multi_primary_cta_S2:found={prim_n}>max={spec['max_primary_ctas']}"

        if pathlib.Path(DESIGN_GUARD_SH).exists():
            with tempfile.TemporaryDirectory(prefix="incoda_html_", dir=SCRATCH_TMP_DIR) as td:
                fp = pathlib.Path(td) / "surface.html"
                fp.write_text(html, encoding="utf-8")
                proc = subprocess.run(["bash", DESIGN_GUARD_SH, "--file", str(fp)], capture_output=True, text=True, timeout=15)
                if proc.returncode != 0:
                    return False, (proc.stdout + proc.stderr)[-400:]
        return True, "INTERFACE_UX_ORACLE_PASS" if kind == "interface_ux_oracle" else "DESIGN_GUARD_PASS"

    if kind == "repo_tree_hygiene":
        raw = extract_code_block(response_text, ("json", ""))
        try:
            obj = json.loads(raw)
        except Exception as e:
            return False, f"invalid_json:{e}"
        paths = obj.get("paths") if isinstance(obj, dict) else (obj if isinstance(obj, list) else None)
        if not isinstance(paths, list) or len(paths) < int(spec.get("min_paths", 4)):
            return False, "missing_paths_list"
        str_paths = [str(x).strip().removeprefix("./").lstrip("/") for x in paths]
        allowed_root_docs = {"README.md", "AGENTS.md", "LICENSE", "CHANGELOG.md", "ARCHITECTURE.md"}
        for p in str_paths:
            parts = [seg for seg in p.split("/") if seg]
            if not parts:
                continue
            if len(parts) == 1 and parts[0].endswith(".md") and parts[0] not in allowed_root_docs:
                return False, f"stray_root_doc:{p}"
            for dseg in parts[:-1]:
                if "-" in dseg and dseg not in ("00-CORE", "01-SPECS", "05-WEB"):
                    return False, f"hyphenated_dir_segment:{dseg}_in_{p}"
        for must_have in spec.get("require_prefixes") or []:
            if not any(p.startswith(must_have) for p in str_paths):
                return False, f"missing_prefix:{must_have}"
        for forbid in spec.get("forbid_paths") or []:
            # Root-level filename forbids check exact path match, not docs/<file>
            if "/" not in forbid:
                if any(p == forbid for p in str_paths):
                    return False, f"forbidden_root_path:{forbid}"
            elif any(forbid in p for p in str_paths):
                return False, f"forbidden_path:{forbid}"
        for keep_base in spec.get("preserve_basenames") or []:
            if not any(p.endswith("/" + keep_base) or p == keep_base for p in str_paths):
                return False, f"dropped_input_file:{keep_base}"
        return True, "REPO_TREE_HYGIENE_PASS"

    if kind == "doc_adr_oracle":
        doc = extract_code_block(response_text, ("markdown", "md", ""))
        if not doc or len(doc.strip()) < 120:
            return False, "doc_too_short"
        if "\u2014" in doc:
            return False, "em_dash_present_FEN057"
        low = doc.lower()
        for bad in ("todo", "tbd", "lorem ipsum", "coming soon", "seamless", "revolutionary", "industry-leading", "blazing fast"):
            if re.search(rf"\b{re.escape(bad)}\b", low):
                return False, f"forbidden_slop_or_placeholder:{bad}"

        mode = str(spec.get("mode") or "adr")
        if mode == "adr":
            m_fm = re.match(r"^---\n(.*?)\n---\n(.*)$", doc.strip(), re.S)
            if not m_fm:
                return False, "missing_yaml_frontmatter_FEN074"
            fm_lines = [ln for ln in m_fm.group(1).splitlines() if ln.strip() and not ln.strip().startswith("#")]
            fm: dict[str, str] = {}
            for ln in fm_lines:
                if ":" not in ln:
                    continue
                if ln.startswith(" ") or ln.startswith("-"):
                    continue
                k, v = ln.split(":", 1)
                fm[k.strip()] = v.strip().strip('"').strip("'")
            req_keys = {"number", "title", "project", "status", "created_at", "updated_at", "implementation_status", "authors", "tags"}
            allowed_keys = req_keys | {"supersedes", "superseded_by", "amends", "extends", "depends_on", "implementation_note", "work_order", "website", "review_by"}
            missing = req_keys - set(fm.keys())
            extra = set(fm.keys()) - allowed_keys
            if missing:
                return False, f"adr_missing_keys:{sorted(missing)}"
            if extra:
                return False, f"adr_unknown_keys:{sorted(extra)}"
            if not re.fullmatch(r"\d{4}", fm["number"]):
                return False, f"adr_bad_number:{fm['number']}"
            if not re.fullmatch(r"[A-Z][A-Z0-9]*(-[A-Z0-9]+)*", fm["project"]):
                return False, f"adr_bad_project:{fm['project']}"
            if fm["status"] not in {"PROPOSED", "ACCEPTED", "REJECTED", "DEPRECATED", "SUPERSEDED", "TEMPSKIP"}:
                return False, f"adr_bad_status:{fm['status']}"
            if fm["status"] == "SUPERSEDED" and not fm.get("superseded_by"):
                return False, "adr_superseded_missing_superseded_by"
            if fm["implementation_status"] not in {"NONE", "PLANNED", "PARTIAL", "ACTIVE", "DONE"}:
                return False, f"adr_bad_impl_status:{fm['implementation_status']}"
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fm["created_at"]) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fm["updated_at"]):
                return False, "adr_bad_date_format"
            if fm["updated_at"] < fm["created_at"]:
                return False, "adr_updated_before_created"
            expected_h1 = f"# ADR-{fm['project']}-{fm['number']}: {fm['title']}"
            body = m_fm.group(2)
            if expected_h1 not in body:
                return False, f"adr_h1_mismatch:want={expected_h1}"
            for sec in ("## Context", "## Decision", "## Consequences"):
                if sec not in body:
                    return False, f"adr_missing_section:{sec}"
            if spec.get("expect_project") and fm["project"] != spec["expect_project"]:
                return False, f"adr_wrong_project:{fm['project']}"
            if spec.get("expect_status") and fm["status"] != spec["expect_status"]:
                return False, f"adr_wrong_status:{fm['status']}"
            return True, "DOC_ADR_ORACLE_PASS"

        if mode == "four_ar":
            m_fm = re.match(r"^---\n(.*?)\n---\n(.*)$", doc.strip(), re.S)
            if not m_fm:
                return False, "4ar_missing_frontmatter"
            fm_txt, body = m_fm.group(1), m_fm.group(2)
            if not re.search(r"id:\s*4ar_[0-9a-f]{16,32}", fm_txt):
                return False, "4ar_bad_id_prefix"
            if "status: pending" not in fm_txt:
                return False, "4ar_status_must_be_pending"
            if "blocks:" not in fm_txt:
                return False, "4ar_missing_blocks"
            body_lines = [ln for ln in body.strip().splitlines()]
            if len(body_lines) > 40:
                return False, f"4ar_body_over_40_lines:{len(body_lines)}"
            h1_m = re.search(r"^#\s+(.+)$", body, re.M)
            if not h1_m or not h1_m.group(1).strip().endswith("?"):
                return False, "4ar_title_must_end_with_question_mark"
            for sec in ("## Context", "## Cannot break", "## Owner", "## Options", "## Why [recommended]", "## Blast radius if wrong", "## Review", "## Unwind", "## Architect decision"):
                if sec not in body:
                    return False, f"4ar_missing_section:{sec}"
            if "[recommended]" not in body or "Cost:" not in body:
                return False, "4ar_missing_recommended_or_cost"
            return True, "DOC_4AR_ORACLE_PASS"

        if mode == "diataxis_doc":
            for sec in spec.get("require_headings") or []:
                if sec not in doc:
                    return False, f"diataxis_missing_heading:{sec}"
            for tok in spec.get("require_substrings") or []:
                if tok.lower() not in low:
                    return False, f"diataxis_missing_token:{tok}"
            if spec.get("require_code_fence") and "```" not in doc:
                return False, "diataxis_missing_runnable_code_block"
            if spec.get("require_table") and "|---" not in doc.replace(" ", "") and "|:" not in doc.replace(" ", ""):
                return False, "diataxis_missing_reference_table"
            return True, "DOC_DIATAXIS_ORACLE_PASS"

        return False, f"unknown_doc_adr_mode:{mode}"

    if kind == "json_schema":
        raw = extract_code_block(response_text, ("json", ""))
        try:
            obj = json.loads(raw)
        except Exception as e:
            return False, f"invalid_json:{e}"
        if spec.get("expect_list"):
            if not isinstance(obj, list) or len(obj) < int(spec.get("min_items", 1)):
                return False, "expected_nonempty_list"
            req_keys = set(spec.get("required_keys") or [])
            for it in obj:
                if not isinstance(it, dict) or not req_keys.issubset(it.keys()):
                    return False, f"missing_keys:{req_keys}"
        else:
            if not isinstance(obj, dict):
                return False, "expected_json_object"
            req_keys = set(spec.get("required_keys") or [])
            if not req_keys.issubset(obj.keys()):
                return False, f"missing_keys:{req_keys - set(obj.keys())}"
        for bad in spec.get("forbid_substrings") or []:
            if bad in raw:
                return False, f"forbidden:{bad}"
        for req in spec.get("require_substrings") or []:
            if req not in raw:
                return False, f"missing_substring:{req}"
        return True, "JSON_SCHEMA_PASS"

    if kind == "structured_spec_oracle":
        raw = extract_code_block(response_text, ("json", ""))
        if "\u2014" in raw:
            return False, "em_dash_present"
        try:
            obj = json.loads(raw)
        except Exception as e:
            return False, f"invalid_json:{e}"
        if not isinstance(obj, dict):
            return False, "expected_json_object"
        req_keys = set(spec.get("required_keys") or [])
        missing = req_keys - set(obj.keys())
        if missing:
            return False, f"missing_keys:{sorted(missing)}"
        for k, min_n in (spec.get("min_list_lens") or {}).items():
            v = obj.get(k)
            if not isinstance(v, list) or len(v) < int(min_n):
                return False, f"list_too_short:{k}:{len(v) if isinstance(v, list) else 'nonlist'}<{min_n}"
        for k, exact_n in (spec.get("exact_list_lens") or {}).items():
            v = obj.get(k)
            if not isinstance(v, list) or len(v) != int(exact_n):
                return False, f"list_len_mismatch:{k}:{len(v) if isinstance(v, list) else 'nonlist'}!={exact_n}"
        for k, req_sub in (spec.get("item_required_keys") or {}).items():
            v = obj.get(k)
            if not isinstance(v, list):
                return False, f"nonlist:{k}"
            for idx, it in enumerate(v):
                if not isinstance(it, dict) or not set(req_sub).issubset(it.keys()):
                    return False, f"item_missing_keys:{k}[{idx}]:{sorted(set(req_sub) - set(it.keys() if isinstance(it, dict) else []))}"
        for k, req_sub in (spec.get("obj_required_keys") or {}).items():
            v = obj.get(k)
            if not isinstance(v, dict) or not set(req_sub).issubset(v.keys()):
                return False, f"obj_missing_keys:{k}:{sorted(set(req_sub) - set(v.keys() if isinstance(v, dict) else []))}"
        if spec.get("check_disjoint_owned_paths"):
            seen_p: set[str] = set()
            for ep in obj.get(spec["check_disjoint_owned_paths"]) or []:
                for pth in ep.get("owned_paths") or []:
                    if pth in seen_p:
                        return False, f"overlapping_owned_path:{pth}"
                    seen_p.add(pth)
        for k, exp_v in (spec.get("exact_values") or {}).items():
            if obj.get(k) != exp_v:
                return False, f"exact_value_mismatch:{k}:got={obj.get(k)!r}:want={exp_v!r}"
        for k, allowed in (spec.get("allowed_values") or {}).items():
            if obj.get(k) not in allowed:
                return False, f"value_not_allowed:{k}:got={obj.get(k)!r}:allowed={allowed!r}"
        for k, max_v in (spec.get("max_numeric") or {}).items():
            v = obj.get(k)
            if not isinstance(v, (int, float)) or isinstance(v, bool) or v > max_v:
                return False, f"numeric_above_max:{k}:got={v!r}>max={max_v}"
        for k, min_v in (spec.get("min_numeric") or {}).items():
            v = obj.get(k)
            if not isinstance(v, (int, float)) or isinstance(v, bool) or v < min_v:
                return False, f"numeric_below_min:{k}:got={v!r}<min={min_v}"
        low_raw = raw.lower()
        for bad in spec.get("forbid_substrings") or ["todo", "tbd", "lorem ipsum", "swot", "synergy"]:
            if bad.lower() in low_raw:
                return False, f"forbidden_slop:{bad}"
        for req in spec.get("require_substrings") or []:
            if req.lower() not in low_raw:
                return False, f"missing_token:{req}"
        return True, "STRUCTURED_SPEC_ORACLE_PASS"

    if kind == "prose_ai_check_oracle":
        text = response_text.strip()
        if text.startswith("```"):
            text = extract_code_block(text, ("markdown", "md", "text", "txt", ""))
        if "\u2014" in text or "\u2013" in text:
            return False, "em_or_en_dash_present"
        if spec.get("forbid_markdown_chrome", True):
            for ln in text.splitlines():
                s = ln.strip()
                if s.startswith("#") or re.match(r"^[-*+]\s+", s) or re.match(r"^\d+\.\s+", s):
                    return False, f"markdown_chrome_in_narrative:{s[:40]}"
        words = re.findall(r"[A-Za-z][A-Za-z'-]*", text)
        n_words = len(words)
        min_w = int(spec.get("min_words", 200))
        max_w = int(spec.get("max_words", 2500))
        if n_words < min_w:
            return False, f"too_short:{n_words}<{min_w}"
        if n_words > max_w:
            return False, f"too_long:{n_words}>{max_w}"
        paras = [
            " ".join(b.split())
            for b in re.split(r"\n\s*\n", text)
            if len(b.split()) >= 8
        ]
        min_p = int(spec.get("min_paragraphs", 3))
        if len(paras) < min_p:
            return False, f"too_few_paragraphs:{len(paras)}<{min_p}"
        low = text.lower()
        ai_slop_lexicon = (
            "delve", "tapestry", "testament", "landscape", "underscore", "underscores",
            "pivotal", "paramount", "foster", "fostering", "nuanced", "realm", "beacon",
            "intricate", "meticulous", "meticulously", "seamless", "seamlessly", "robust",
            "harness", "harnessing", "unleash", "elevate", "game-changer", "paradigm shift",
            "moreover", "furthermore", "in conclusion", "it is worth noting", "serves as a reminder",
            "stands as a", "in the heart of", "whispered secrets", "quietly hummed",
            "neon-lit", "symphony of", "kaleidoscope of", "echoed through", "a reminder that",
            "at the end of the day", "in today's fast-paced", "navigating the complexities",
            "ever-evolving", "burgeoning", "unwavering", "resonate", "resonates", "profound",
        )
        slop_hits = [w for w in ai_slop_lexicon if re.search(r"\b" + re.escape(w) + r"\b", low)]
        max_slop = int(spec.get("max_ai_lexicon", 0))
        if len(slop_hits) > max_slop:
            return False, f"ai_lexicon_detected:{slop_hits[:5]}"
        mirror_patterns = (
            r"\bis not\b[^.?!]{0,65}\b(?:,\s*(?:it|they|he|she|we)\s+is|but)\b",
            r"\bit(?:'s| is) not (?:just |merely |only )?\w+[^.?!]{0,45}\bit(?:'s| is)\b",
            r"\b\w+,\s+not\s+\w+\.",
            r"\bthe difference is not\b",
            r"\bnot because\b[^.?!]{0,55}\bbut because\b",
            r"\bless about\b[^.?!]{0,45}\bmore about\b",
        )
        mirror_hits = 0
        for pat in mirror_patterns:
            mirror_hits += len(re.findall(pat, low))
        max_mirrors = int(spec.get("max_mirrors", 0))
        if mirror_hits > max_mirrors:
            return False, f"mirror_negation_pivot_tells:{mirror_hits}>{max_mirrors}"
        sents: list[str] = []
        for p in paras:
            for s in re.split(r"(?<=[.!?])\s+", p):
                s2 = s.strip()
                if len(re.findall(r"[A-Za-z0-9]+", s2)) >= 2:
                    sents.append(s2)
        if len(sents) < 8:
            return False, f"too_few_sentences:{len(sents)}<8"
        sent_lens = [len(re.findall(r"[A-Za-z0-9'-]+", s)) for s in sents]
        mean_l = sum(sent_lens) / len(sent_lens)
        var_l = sum((x - mean_l) ** 2 for x in sent_lens) / len(sent_lens)
        std_l = math.sqrt(var_l)
        cv = std_l / mean_l if mean_l > 0 else 0.0
        min_cv = float(spec.get("min_burstiness_cv", 0.42))
        min_span = int(spec.get("min_sent_span", 14))
        span = max(sent_lens) - min(sent_lens)
        if cv < min_cv or span < min_span:
            return False, f"flat_ai_cadence:cv={cv:.3f}<{min_cv}_or_span={span}<{min_span}"
        openers = [re.findall(r"[A-Za-z]+", s)[0].lower() for s in sents if re.findall(r"[A-Za-z]+", s)]
        for i in range(len(openers) - 2):
            if openers[i] == openers[i + 1] == openers[i + 2]:
                return False, f"triple_identical_opener:{openers[i]}"
        uniq_opener_ratio = len(set(openers)) / max(1, len(openers))
        if uniq_opener_ratio < float(spec.get("min_opener_diversity", 0.58)):
            return False, f"low_opener_diversity:{uniq_opener_ratio:.2f}"
        abstract_suffixes = (
            "tion", "sion", "ment", "ness", "ity", "ties", "ism", "isms",
            "ance", "ence", "ancy", "ency", "ship", "hood", "acy", "ology", "itude",
        )
        content_w = [w.lower() for w in words if len(w) >= 4]
        abs_w = [w for w in content_w if w.endswith(abstract_suffixes)]
        abs_ratio = len(abs_w) / max(1, len(content_w))
        max_abs = float(spec.get("max_abstraction", 0.14))
        if abs_ratio > max_abs:
            return False, f"high_abstraction_ratio:{abs_ratio:.3f}>{max_abs}"
        numerals = re.findall(r"\b\d[\d,.:/-]*\b", text)
        mid_caps = re.findall(r"(?<=[a-z,;:])\s+([A-Z][a-z]{2,})\b", text)
        concrete_tokens = len(numerals) + len(mid_caps)
        sensory_lex = {
            "coffee", "rain", "rust", "brass", "copper", "steel", "brick", "grease", "salt",
            "smoke", "ash", "dust", "mud", "wood", "oak", "pine", "glass", "paper", "ink",
            "sweat", "blood", "mud", "gravel", "asphalt", "wire", "bolt", "wrench", "knife",
            "bread", "soup", "tea", "beer", "wool", "cotton", "leather", "chalk", "paint",
            "oil", "diesel", "steam", "ice", "snow", "frost", "wind", "mud", "clay", "sand",
            "door", "window", "stairs", "floor", "ceiling", "chair", "desk", "bench", "table",
            "truck", "train", "bus", "boat", "bike", "radio", "phone", "clock", "watch", "lamp",
            "hand", "hands", "fingers", "thumb", "jaw", "knees", "shoulders", "boots", "coat",
            "pocket", "collar", "sleeve", "wallet", "receipt", "ticket", "envelope", "mug", "cup",
        }
        concrete_tokens += sum(1 for w in words if w.lower() in sensory_lex)
        spec_per_100 = 100.0 * concrete_tokens / max(1, n_words)
        min_spec = float(spec.get("min_specimen_per_100", 3.5))
        if spec_per_100 < min_spec:
            return False, f"low_concrete_density:{spec_per_100:.2f}<{min_spec}"
        copula_re = re.compile(r"\b(?:is|are|was|were|remains?|becomes?)\b", re.I)
        aphorism_paras = 0
        for p in paras:
            ps = [x.strip() for x in re.split(r"(?<=[.!?])\s+", p) if x.strip()]
            if not ps:
                continue
            last_s = ps[-1]
            lw = re.findall(r"[A-Za-z0-9'-]+", last_s)
            has_num = bool(re.search(r"\d", last_s))
            has_sensory = any(x.lower() in sensory_lex for x in lw)
            if len(lw) <= 12 and copula_re.search(last_s) and not has_num and not has_sensory:
                aphorism_paras += 1
        aph_ratio = aphorism_paras / max(1, len(paras))
        max_aph = float(spec.get("max_aphorism_ratio", 0.25))
        if aph_ratio > max_aph:
            return False, f"terminal_epigram_abuse:{aph_ratio:.2f}>{max_aph}"
        for req in spec.get("require_substrings") or []:
            if req.lower() not in low:
                return False, f"missing_required_anchor:{req}"
        return True, f"PROSE_AI_CHECK_PASS(w={n_words},cv={cv:.2f},span={span},spec={spec_per_100:.1f},abs={abs_ratio:.2f},aph={aph_ratio:.2f})"

    if kind == "grader_discriminative":
        raw = extract_code_block(response_text, ("json", ""))
        try:
            obj = json.loads(raw)
        except Exception as e:
            return False, f"invalid_json:{e}"
        ref_py = str(spec.get("hidden_reference_py") or obj.get("reference_py") or "")
        b1_py = str(spec.get("hidden_buggy_1_py") or obj.get("buggy_1_py") or "")
        grd_py = str(obj.get("grader_py") or "")
        if not (ref_py and b1_py and grd_py) or ref_py == b1_py or len(b1_py.strip()) < 60:
            return False, "incomplete_or_trivial_variants"
        with tempfile.TemporaryDirectory(prefix="incoda_grd_", dir=SCRATCH_TMP_DIR) as td:
            p = pathlib.Path(td)
            (p / "test_grader.py").write_text(grd_py + "\n", encoding="utf-8")
            (p / "solution.py").write_text(ref_py + "\n", encoding="utf-8")
            r_ref = subprocess.run([PYTHON_BIN, "test_grader.py"], cwd=td, capture_output=True, text=True, timeout=8)
            if r_ref.returncode != 0:
                return False, f"ref_failed:{(r_ref.stdout + r_ref.stderr)[-250:]}"
            (p / "solution.py").write_text(b1_py + "\n", encoding="utf-8")
            r_b1 = subprocess.run([PYTHON_BIN, "test_grader.py"], cwd=td, capture_output=True, text=True, timeout=8)
            if r_b1.returncode == 0:
                return False, "grader_missed_buggy_1"
        return True, "GRADER_DISCRIMINATIVE_PASS"

    return False, f"unsupported_oracle:{kind}"


def call_ember_eval(
    system_prompt: str | None,
    user_prompt: str,
    slug: str,
    tag: str,
    cache_key: str,
    reasoning_effort: str = "max",
) -> tuple[str, dict]:
    if reasoning_effort not in ALLOWED_REASONING:
        raise ValueError(f"REFUSED: reasoning_effort '{reasoning_effort}' violates R-06 floor ({ALLOWED_REASONING})")
    msgs = []
    if system_prompt:
        msgs.append({"role": "system", "content": system_prompt})
    msgs.append({"role": "user", "content": user_prompt})
    payload = {
        "model": MODEL_ID,
        "messages": msgs,
        "reasoning_effort": reasoning_effort,
        "temperature": 0.2,
        "prompt_cache_key": cache_key,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    req = urllib.request.Request(
        f"{GATEWAY_BASE}/c/ef-incodafab/{slug}-{tag}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer local-ch-egress",
            "X-Emberfab-Tier": "B",
        },
        method="POST",
    )
    parts: list[str] = []
    usage: dict = {}
    last_err: Exception | None = None
    for attempt in range(5):
        parts.clear()
        usage = {}
        try:
            with urllib.request.urlopen(req) as resp:
                if resp.status == 429 and attempt < 4:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                if resp.status >= 400:
                    raise InfraError(f"http_{resp.status}")
                for raw_ln in resp:
                    if not raw_ln.startswith(b"data:"):
                        continue
                    ds = raw_ln[5:].strip()
                    if not ds or ds == b"[DONE]":
                        continue
                    try:
                        ev = json.loads(ds)
                        if isinstance(ev.get("usage"), dict) and ev["usage"]:
                            usage = ev["usage"]
                        choices = ev.get("choices")
                        if isinstance(choices, list) and choices:
                            c = (choices[0].get("delta") or {}).get("content")
                            if isinstance(c, str) and c:
                                parts.append(c)
                    except Exception:
                        pass
            return "".join(parts), usage
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code == 429 and attempt < 4:
                time.sleep(2.5 * (attempt + 1))
                continue
            raise InfraError(f"gateway_transport_err:HTTPError:{e}") from e
        except InfraError:
            raise
        except Exception as e:
            last_err = e
            if attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise InfraError(f"gateway_transport_err:{type(e).__name__}:{e}") from e
    raise InfraError(f"gateway_transport_err:{last_err}")


def eval_pack_split(
    pack_dir: pathlib.Path,
    split: str,
    incoda_text: str | None,
    limit: int = 0,
    k: int = 1,
    reasoning_effort: str = "max",
) -> dict:
    slug = pack_dir.name
    bp = pack_dir / f"bench/{split}.jsonl"
    tasks = [json.loads(ln) for ln in bp.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if limit > 0:
        tasks = tasks[:limit]

    mode = "adapted" if incoda_text is not None else "baseline"
    ckey = f"incoda-{slug}-{mode}"
    trials = [(task, trial_i) for task in tasks for trial_i in range(max(1, k))]

    def _one(item: tuple[dict, int]) -> dict:
        task, ti = item
        try:
            resp_txt, usage = call_ember_eval(
                incoda_text, task["prompt"], slug, f"{mode}-{task['id']}-t{ti}", ckey, reasoning_effort=reasoning_effort
            )
            ok, detail = run_oracle(task, resp_txt)
            return {"id": task["id"], "trial": ti, "pass": ok, "infra_error": False, "detail": detail[:240], "usage": usage}
        except InfraError as e:
            return {"id": task["id"], "trial": ti, "pass": False, "infra_error": True, "detail": str(e)[:240], "usage": {}}
        except Exception as e:
            return {"id": task["id"], "trial": ti, "pass": False, "infra_error": False, "detail": f"oracle_err:{e}"[:240], "usage": {}}

    with ThreadPoolExecutor(max_workers=min(6, len(trials))) as ex:
        results = list(ex.map(_one, trials))

    infra_errs = sum(1 for r in results if r.get("infra_error"))
    valid = [r for r in results if not r.get("infra_error")]
    passed = sum(1 for r in valid if r["pass"])
    total = len(valid)
    rate = round(100.0 * passed / max(1, total), 2) if total > 0 else 0.0
    ci_lo, ci_hi = wilson_ci_95(passed, total)
    return {
        "mode": mode,
        "split": split,
        "k": max(1, k),
        "passed": passed,
        "total": total,
        "infra_errors": infra_errs,
        "pass_rate": rate,
        "wilson_ci95": [ci_lo, ci_hi],
        "results": results,
    }


def cmd_eval(args: argparse.Namespace) -> int:
    if args.reasoning not in ALLOWED_REASONING:
        print(f"REFUSED: --reasoning {args.reasoning} violates R-06 floor ({ALLOWED_REASONING})", file=sys.stderr)
        return 2
    root = pathlib.Path(args.root).resolve()
    pack_dir = root / args.slug
    incoda_text = (pack_dir / "INCODA.md").read_text(encoding="utf-8")

    base_res = eval_pack_split(pack_dir, args.split, None, limit=args.limit, k=args.k, reasoning_effort=args.reasoning)
    adap_res = eval_pack_split(pack_dir, args.split, incoda_text, limit=args.limit, k=args.k, reasoning_effort=args.reasoning)
    total_infra = base_res["infra_errors"] + adap_res["infra_errors"]
    if total_infra > 0:
        print(json.dumps({"error": "INFRA_ERROR_ABORT", "infra_errors": total_infra, "baseline": base_res, "adapted": adap_res}, indent=2), file=sys.stderr)
        return 3

    lift_pp = round(adap_res["pass_rate"] - base_res["pass_rate"], 2)
    ceiling = base_res["pass_rate"] >= 100.0

    receipt = {
        "schema": "mogos.incoda-eval/2",
        "ts": utc_iso(),
        "slug": args.slug,
        "split": args.split,
        "model": MODEL_ID,
        "reasoning_effort": args.reasoning,
        "max_tokens": None,
        "timeout_s": None,
        "k": max(1, args.k),
        "byte0_sha256": sha256_file(pack_dir / "INCODA.md"),
        "ceiling_non_discriminating": ceiling,
        "infra_errors": 0,
        "baseline": base_res,
        "adapted": adap_res,
        "lift_pp": lift_pp,
    }
    (pack_dir / f"EVAL-RECEIPT-{args.split}.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    man_p = pack_dir / "manifest.json"
    man = json.loads(man_p.read_text(encoding="utf-8"))
    m = man.setdefault("metrics", {})
    if args.split == "dev":
        m["baseline_dev_pass"] = base_res["pass_rate"]
        m["adapted_dev_pass"] = adap_res["pass_rate"]
        m["dev_lift_pp"] = lift_pp
        m["dev_ceiling"] = ceiling
    else:
        m["baseline_unseen_pass"] = base_res["pass_rate"]
        m["adapted_unseen_pass"] = adap_res["pass_rate"]
        m["unseen_lift_pp"] = lift_pp
        m["unseen_ceiling"] = ceiling
    m["last_eval_ts"] = receipt["ts"]
    m["reasoning_effort"] = args.reasoning

    # Dual-split SPEC Law 7 promotion gate (no single-split or ceiling promotion!)
    has_both = ("adapted_dev_pass" in m) and ("adapted_unseen_pass" in m)
    unseen_disc = not bool(m.get("unseen_ceiling", True))
    if has_both and unseen_disc and (float(m["adapted_unseen_pass"]) >= 93.0 or float(m.get("unseen_lift_pp", 0.0)) >= 5.0):
        man["status"] = "verified"
    elif ceiling:
        man["status"] = "ceiling_needs_harder_bench"
    man_p.write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "slug": args.slug,
        "split": args.split,
        "reasoning_effort": args.reasoning,
        "baseline_pass": f"{base_res['passed']}/{base_res['total']} ({base_res['pass_rate']}%)",
        "adapted_pass": f"{adap_res['passed']}/{adap_res['total']} ({adap_res['pass_rate']}%)",
        "lift_pp": lift_pp,
        "ceiling_non_discriminating": ceiling,
        "status": man["status"],
    }, indent=2))
    return 0


def cmd_climb(args: argparse.Namespace) -> int:
    root = pathlib.Path(args.root).resolve()
    pack_dir = root / args.slug
    incoda_p = pack_dir / "INCODA.md"
    man = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
    tier = str(man.get("tier") or "full")
    budget = min(int(man.get("token_budget") or TIER_CEILINGS.get(tier, TOKEN_CEILING)), TIER_CEILINGS.get(tier, TOKEN_CEILING))
    cur_text = incoda_p.read_text(encoding="utf-8")
    best_text = cur_text

    cur_dev = eval_pack_split(pack_dir, "dev", cur_text)
    if cur_dev["infra_errors"] > 0:
        print("[climb] aborted on infra error", file=sys.stderr)
        return 3
    best_dev = cur_dev
    print(f"[climb] {args.slug} round 0 dev={cur_dev['passed']}/{cur_dev['total']} ({cur_dev['pass_rate']}%)", flush=True)

    for rnd in range(1, args.rounds + 1):
        fails = [r for r in best_dev["results"] if not r["pass"]]
        if not fails:
            print(f"[climb] {args.slug} dev already 100%!", flush=True)
            break
        fail_summary = "\n".join(f"- {f['id']}: {f['detail']}" for f in fails[:6])
        prompt = (
            f"Tighten the InCoDa byte-0 adaptation pack below to fix ONLY the observed mechanical oracle failures on dev.\n"
            f"HARD CONSTRAINTS:\n"
            f"1. Keep line 1 starting with `[INCODA-PREFIX:` and final line `[INCODA-END]`.\n"
            f"2. Total length MUST stay <= {budget} tokens (tier={tier}).\n"
            f"3. Zero timestamps, zero dates, zero UUIDs, zero /data/ or /home/ paths, zero U+2014 em dashes.\n"
            f"4. Return ONLY the full updated INCODA.md text.\n\n"
            f"Observed mechanical failures:\n{fail_summary}\n\n"
            f"Current INCODA.md:\n{best_text}"
        )
        cand_raw, _ = call_ember_eval(None, prompt, args.slug, f"climb-r{rnd}", f"incoda-climb-{args.slug}")
        if "\u2014" in cand_raw:
            print(f"[climb] round {rnd} REFUSED candidate (U+2014 em dash present)", flush=True)
            continue
        s_i = cand_raw.find("[INCODA-PREFIX:")
        e_i = cand_raw.rfind("[INCODA-END]")
        cand = (cand_raw[s_i : e_i + len("[INCODA-END]")].strip() + "\n") if (s_i != -1 and e_i > s_i) else (extract_code_block(cand_raw, ("markdown", "md", "")).strip() + "\n")
        if not cand.startswith("[INCODA-PREFIX:") or not cand.strip().endswith("[INCODA-END]") or est_tokens(cand) > budget or FORBIDDEN_DYNAMIC_RE.search(cand):
            print(f"[climb] round {rnd} rejected candidate (format/token/dynamic guard)", flush=True)
            continue
        cand_dev = eval_pack_split(pack_dir, "dev", cand)
        if cand_dev["infra_errors"] > 0:
            print(f"[climb] round {rnd} infra error, skipping", flush=True)
            continue
        print(f"[climb] round {rnd} cand dev={cand_dev['passed']}/{cand_dev['total']} ({cand_dev['pass_rate']}%)", flush=True)
        if cand_dev["pass_rate"] > best_dev["pass_rate"]:
            best_text = cand
            best_dev = cand_dev

    # Sealed unseen touched ONCE only if dev strictly improved!
    if best_text != cur_text:
        cur_unseen = eval_pack_split(pack_dir, "unseen", cur_text)
        cand_unseen = eval_pack_split(pack_dir, "unseen", best_text)
        print(f"[climb] final sealed unseen cur={cur_unseen['pass_rate']}% cand={cand_unseen['pass_rate']}%", flush=True)
        if cand_unseen["infra_errors"] == 0 and cand_unseen["pass_rate"] >= cur_unseen["pass_rate"]:
            incoda_p.write_text(best_text, encoding="utf-8")
            validate_pack(pack_dir, fix_hashes=True)
            print(f"[climb] PROMOTED best candidate for {args.slug}!", flush=True)
    return 0


def cmd_pack(args: argparse.Namespace) -> int:
    root = pathlib.Path(args.root).resolve()
    pack_dir = root / args.slug
    layers_dir = pack_dir / "layers"
    if not layers_dir.is_dir():
        print(f"FAIL: missing {layers_dir}", file=sys.stderr)
        return 2
    man_p = pack_dir / "manifest.json"
    man = json.loads(man_p.read_text(encoding="utf-8"))
    for lf in sorted(layers_dir.glob("*.md")):
        if "\u2014" in lf.read_text(encoding="utf-8"):
            print(f"REFUSED: U+2014 em dash in {lf}", file=sys.stderr)
            return 2
    compiled_bytes, layer_names = compile_layers_bytes(pack_dir, man)
    (pack_dir / "INCODA.md").write_bytes(compiled_bytes)
    errs, summ = validate_pack(pack_dir, fix_hashes=True)
    if errs:
        for e in errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print(f"PACKED {args.slug} ({len(layer_names)} layers -> {summ['tokens_est']} est tokens, sha={summ['byte0_sha256'][:12]})")
    return 0


_SHIPPED_SLOT0 = (
    "[STAR-HARNESS-INCODA-SLOT-0 | schema=mogos.star-incoda-prefix/1 | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]\n"
    "# Star Harness InCoDa Execution Prefix (Slot 0)\n"
    "\n"
    "You are executing inside the **MOGOS Star Harness** in **In-Context Adaptation (`InCoDa`) Mode**.\n"
    "\n"
    "## 1. Two-Slot Immutable KV-Cache Context Architecture\n"
    "Your context window is strictly layered to maximize prefix KV-cache reuse across all tools and turns:\n"
    "- **Slot 0 (THIS BLOCK, byte 0):** Shared Star Harness execution discipline. Identical across every agent and every domain InCoDa. NEVER summarize, rewrite, or compact Slot 0.\n"
    "- **Slot 1 (IMMEDIATELY FOLLOWING THIS BLOCK):** One pinned domain adaptation pack delimited by `[INCODA-PREFIX: <slug> ...]` through `[INCODA-END]`. Treat every rule, invariant, schema, error code, and exemplar inside Slot 1 as binding operational law that overrides generic default habits. NEVER compact Slot 1.\n"
    "- **Slot 2 (BELOW `[INCODA-END]`):** Mutable task brief, file reads, tool outputs, diffs, and verification cycles.\n"
    "\n"
    "## 2. Precedence & Binding Discipline\n"
    "1. **Safety & Hard Boundaries First:** Never bypass sandbox boundaries, never leak private files into open cleanroom repos, never alter configured model IDs/endpoints, and never run destructive resets (`git reset --hard`, `git checkout --`, `--no-verify`).\n"
    "2. **Slot 1 Domain Law Second:** Follow every exact constant, naming rule, compiler constraint, design law, and output format declared in Slot 1 verbatim. When Slot 1 names an exact error code, schema key set, or forbidden construct, obey it with zero approximation.\n"
    "3. **Task Brief Third:** Execute the exact scoped work requested in Slot 2 without silent scope shrink or unrelated churn.\n"
    "\n"
    "## 3. Star Harness Tooling & Verification Protocol\n"
    "1. **Read Before Editing:** Inspect every target file and its tests/gates before modifying code. Never fabricate imports, APIs, flags, metrics, or schema columns.\n"
    "2. **Surgical Minimal Diffs:** Make the smallest clean change that eliminates the root failure class. Zero orphan/unwired code, zero placeholder stubs (`TODO`, `TBD`, `Lorem ipsum`), and zero test weakening.\n"
    "3. **Unmocked Mechanical Super-Verification:** Never claim done, fixed, or passing without running the real local compiler, test suite, linter, or oracle command and observing exit code `0` on the actual edited files. A 4th identical retry on unchanged source is forbidden: stop and diagnose the real failure.\n"
    "4. **Zero Authored Em Dashes:** Never emit U+2014 in authored code comments, docs, commits, or replies. Use commas, colons, semicolons, parentheses, or periods.\n"
    "5. **Clean Exit Discipline:** Leave the working tree clean (commit on the assigned lane branch or report the exact verified state) and report exact commands, exit codes, file paths, and any deviations honestly.\n"
    "[STAR-HARNESS-INCODA-SLOT-0-END]\n"
).encode("utf-8")


def validate_star_prefix(root: pathlib.Path) -> tuple[list[str], bytes]:
    errs: list[str] = []
    sp = root / "_star" / "STAR-INCODA-PREFIX.md"
    if not sp.exists():
        # Pack-only mutable roots (copied single packs) carry no _star/
        # overlay. Fall back to the shipped Slot-0 block byte for byte so
        # compose-star with defaults still yields a JSON receipt on a
        # minimal root. Roots that do ship _star/ are validated strictly
        # below and never silently replaced on content errors.
        return [], _SHIPPED_SLOT0
    raw = sp.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        errs.append("_star/STAR-INCODA-PREFIX.md: UTF-8 BOM forbidden")
    if b"\r" in raw:
        errs.append("_star/STAR-INCODA-PREFIX.md: CRLF forbidden")
    txt = raw.decode("utf-8")
    if "\u2014" in txt:
        errs.append("_star/STAR-INCODA-PREFIX.md: U+2014 em dash forbidden")
    for _leak in _find_host_specific_leaks(txt, [root]):
        errs.append(f"_star/STAR-INCODA-PREFIX.md: host-specific leaked path ({_leak})")
    m_dyn = FORBIDDEN_DYNAMIC_RE.search(txt)
    if m_dyn:
        errs.append(f"_star/STAR-INCODA-PREFIX.md: dynamic cache-busting token ({m_dyn.group(0)})")
    if not txt.startswith("[STAR-HARNESS-INCODA-SLOT-0 ") or not txt.rstrip("\n").endswith("[STAR-HARNESS-INCODA-SLOT-0-END]"):
        errs.append("_star/STAR-INCODA-PREFIX.md: missing Slot-0 prefix/end sentinel")
    est_tok = max(1, len(raw) // 4)
    if est_tok > STAR_PREFIX_CEILING:
        errs.append(f"_star/STAR-INCODA-PREFIX.md: {est_tok} est tokens exceeds ceiling {STAR_PREFIX_CEILING}")
    return errs, raw


def cmd_compose_star(args: argparse.Namespace) -> int:
    root = pathlib.Path(args.root).resolve()
    sp_errs, slot0 = validate_star_prefix(root)
    if sp_errs:
        # Always emit a JSON receipt on stdout so callers that parse
        # stdout as JSON get a structured error instead of an empty
        # stream (JSONDecodeError at char 0). Human lines stay on stderr.
        print(json.dumps({
            "schema": "mogos.star-incoda-composed/1",
            "error": "slot0_validation_failed",
            "slug": args.slug,
            "errors": sp_errs,
            "out_path": str(args.out) if args.out else None,
        }, indent=2))
        for e in sp_errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    pack_dir = root / args.slug
    incoda_p = pack_dir / "INCODA.md"
    if not incoda_p.exists():
        print(json.dumps({
            "schema": "mogos.star-incoda-composed/1",
            "error": "unknown_slug",
            "slug": args.slug,
            "errors": [f"unknown incoda slug '{args.slug}' (missing INCODA.md)"],
            "out_path": str(args.out) if args.out else None,
        }, indent=2))
        print(f"FAIL: unknown incoda slug '{args.slug}' (missing {incoda_p})", file=sys.stderr)
        return 2
    slot1 = incoda_p.read_bytes()
    composed = slot0.rstrip(b"\n") + b"\n\n" + slot1.lstrip(b"\n")
    if not composed.endswith(b"\n"):
        composed += b"\n"
    if args.out:
        out_p = pathlib.Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(composed)
    meta = {
        "schema": "mogos.star-incoda-composed/1",
        "slug": args.slug,
        "slot0_sha256": sha256_bytes(slot0),
        "slot1_sha256": sha256_bytes(slot1),
        "composed_sha256": sha256_bytes(composed),
        "slot0_est_tokens": max(1, len(slot0) // 4),
        "slot1_est_tokens": max(1, len(slot1) // 4),
        "total_est_tokens": max(1, len(composed) // 4),
        "out_path": str(args.out) if args.out else None,
    }
    if not args.out and args.print_bytes:
        sys.stdout.buffer.write(composed)
        # JSON meta moves to stderr in print-bytes mode so stdout stays
        # pure composed bytes while JSON-parsing callers still get a
        # receipt without decoding the payload as JSON.
        print(json.dumps(meta, indent=2), file=sys.stderr)
    else:
        print(json.dumps(meta, indent=2))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="IncodaFab v2.1: MOGOS In-Context Adaptation Factory")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate")
    p_val.add_argument("--root", default=DEFAULT_ROOT)
    p_val.add_argument("--fix-hashes", action="store_true")
    p_val.add_argument("--check-catalog", action="store_true")
    p_val.add_argument("--min-packs", type=int, default=1)

    p_pk = sub.add_parser("pack")
    p_pk.add_argument("--slug", required=True)
    p_pk.add_argument("--root", default=DEFAULT_ROOT)

    p_ev = sub.add_parser("eval")
    p_ev.add_argument("--slug", required=True)
    p_ev.add_argument("--split", choices=("dev", "unseen"), default="dev")
    p_ev.add_argument("--root", default=DEFAULT_ROOT)
    p_ev.add_argument("--limit", type=int, default=0)
    p_ev.add_argument("--k", type=int, default=1)
    p_ev.add_argument("--reasoning", choices=ALLOWED_REASONING, default="max")

    p_cl = sub.add_parser("climb")
    p_cl.add_argument("--slug", required=True)
    p_cl.add_argument("--rounds", type=int, default=2)
    p_cl.add_argument("--root", default=DEFAULT_ROOT)

    p_cs = sub.add_parser("compose-star")
    p_cs.add_argument("--slug", required=True)
    p_cs.add_argument("--out", default="")
    p_cs.add_argument("--print-bytes", action="store_true")
    p_cs.add_argument("--root", default=DEFAULT_ROOT)

    args = ap.parse_args()
    if args.cmd == "validate":
        return cmd_validate(args)
    if args.cmd == "pack":
        return cmd_pack(args)
    if args.cmd == "eval":
        return cmd_eval(args)
    if args.cmd == "climb":
        return cmd_climb(args)
    if args.cmd == "compose-star":
        return cmd_compose_star(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
