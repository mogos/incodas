# Layer 3: Tools, Verification Commands & Inline Hygiene Audit Script

## 1. Fast Shell Audit One-Liners
```bash
# Flag stray top-level markdown files outside canonical allowlist
find . -maxdepth 1 -name '*.md' ! -name 'README.md' ! -name 'AGENTS.md' ! -name 'CHANGELOG.md' ! -name 'ARCHITECTURE.md'

# Flag hyphenated directory names inside src/ and packages/ (depths 1..4)
find src packages crates docs tests tools -maxdepth 4 -type d -name '*-*' 2>/dev/null

# Flag loose root scripts (should live under tools/<category>/)
find . -maxdepth 1 \( -name '*.sh' -o -name '*.py' \) ! -name 'gate.sh'

# Check for dead relative markdown links inside docs/ and README.md
python3 -c '
import pathlib, re, sys
root = pathlib.Path(".")
bad = []
for md in [root / "README.md", *root.glob("docs/**/*.md")]:
    if not md.exists(): continue
    for m in re.finditer(r"\]\(([^)#http][^)]*)\)", md.read_text(errors="replace")):
        tgt = (md.parent / m.group(1)).resolve()
        if not tgt.exists(): bad.append((str(md), m.group(1)))
print(f"dead_doc_links={len(bad)}", bad[:10])
sys.exit(1 if bad else 0)
'
```

## 2. Reusable Repo Hygiene Auditor (`tools/audit/tree_hygiene.py`)
```python
#!/usr/bin/env python3
"""Zero-dependency structural hygiene gate for repositories."""
import pathlib, sys

ALLOWED_ROOT_MD = {"README.md", "AGENTS.md", "CHANGELOG.md", "ARCHITECTURE.md"}
SKIP = {".git", "node_modules", "target", "dist", "__pycache__", ".venv"}

def audit(root: pathlib.Path) -> list[str]:
    issues: list[str] = []
    for p in sorted(root.iterdir()):
        if p.name in SKIP:
            continue
        if p.is_file() and p.suffix == ".md" and p.name not in ALLOWED_ROOT_MD:
            issues.append(f"STRAY_ROOT_DOC: {p.name} -> move to docs/<category>/")
        if p.is_file() and p.suffix in (".sh", ".py") and p.name != "gate.sh":
            issues.append(f"LOOSE_ROOT_SCRIPT: {p.name} -> move to tools/<category>/")
    for base in ("src", "packages", "crates", "tests", "docs", "tools"):
        bdir = root / base
        if not bdir.is_dir():
            continue
        for d in sorted(bdir.rglob("*")):
            if d.is_dir() and not any(s in d.parts for s in SKIP) and "-" in d.name:
                issues.append(f"HYPHEN_DIR: {d.relative_to(root)} -> split into nested category/name/")
    return issues

if __name__ == "__main__":
    errs = audit(pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "."))
    for e in errs:
        print(e)
    sys.exit(1 if errs else 0)
```
