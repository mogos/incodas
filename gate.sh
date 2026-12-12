#!/usr/bin/env bash
# Mechanical gate for mogos/incodas (00-CORE/incodas).
# Single entry gate: syntax check, pack validation, byte scans, unit tests.
# Exits non-zero on the first failing step (set -euo pipefail).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

# Fail fast on any shell syntax error in this script before running steps.
bash -n "$ROOT/gate.sh"

# Validate all packs (46 expected) and require CATALOG.json to be in sync.
python3 tools/incodafab.py validate --root "$ROOT" --min-packs 46 --check-catalog

# Byte-level scans. The em-dash needle is built with chr(0x2014) so this
# file never embeds the literal character. Leak rules mirror the precise
# fencing in tools/incodafab.py and tests/test_leakage_fencing.py: the
# resolved workspace root, the real home directory, a home-user path, a
# root-directory path, and a worktrees path with a following segment.
# Bare documented tokens without a trailing user segment are not flagged.
python3 - "$ROOT" <<'PY'
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1]).resolve()

# Layer 1: U+2014 em-dash byte scan over the whole tree (except .git and
# __pycache__), mirroring the previous grep refusal (exit 2).
needle = chr(0x2014).encode("utf-8")
hits = []
for path in sorted(root.rglob("*")):
    if not path.is_file():
        continue
    parts = path.relative_to(root).parts
    if ".git" in parts or "__pycache__" in parts:
        continue
    try:
        data = path.read_bytes()
    except OSError as exc:
        print("gate scan: unreadable file %s: %s" % (path, exc), file=sys.stderr)
        sys.exit(2)
    if needle in data:
        hits.append(str(path.relative_to(root)))
if hits:
    print("REFUSED: U+2014 em dash found in:", file=sys.stderr)
    for hit in hits:
        print("  " + hit, file=sys.stderr)
    sys.exit(2)

# Layer 2: leaked local absolute paths in public artifacts.
home_user_re = re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+/")
worktrees_re = re.compile(r"/data/\.worktrees/[A-Za-z0-9._-]+")
root_slash = "/" + "root" + "/"


def bounded(candidate, text):
    pattern = r"(?<![A-Za-z0-9._/-])" + re.escape(candidate) + r"(?![A-Za-z0-9._/-])"
    return re.search(pattern, text) is not None


candidates = []
for cand in (str(root),):
    if cand and cand != "/" and cand not in candidates:
        candidates.append(cand)
try:
    home = str(pathlib.Path.home())
except Exception:
    home = ""
if home and home != "/" and home not in candidates:
    candidates.append(home)

public = []
for name in ("CATALOG.json", "README.md", "SPEC.md", "gate.sh"):
    path = root / name
    if path.is_file():
        public.append(path)
for pattern in ("*/INCODA.md", "*/manifest.json", "*/layers/*.md", "*/bench/*.jsonl"):
    public.extend(root.glob(pattern))
public = sorted(set(public))

leaks = []
for path in public:
    rel = str(path.relative_to(root))
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print("gate scan: unreadable artifact %s: %s" % (rel, exc), file=sys.stderr)
        sys.exit(3)
    for cand in candidates:
        if cand + "/" in text or (len(cand) >= 8 and bounded(cand, text)):
            leaks.append(rel + ": leaked local path " + cand + "/")
    if root_slash in text:
        leaks.append(rel + ": leaked local path " + root_slash)
    match = home_user_re.search(text)
    if match:
        leaks.append(rel + ": leaked local path " + match.group(0))
    match = worktrees_re.search(text)
    if match:
        leaks.append(rel + ": leaked local path " + match.group(0))
if leaks:
    print("REFUSED: leaked local absolute paths in public artifacts:", file=sys.stderr)
    for leak in leaks:
        print("  " + leak, file=sys.stderr)
    sys.exit(3)
PY

python3 -m unittest discover -s tests -v

echo "INCODAS_GATE_PASS"
