# Tools, Schemas, and Reference Calculations

## libssloc API surface

- `repositoryCensus`: language-aware per-repository census producing `code`, `comment`, and `blank` line counts via the streaming lexer.
- `censusFleet`: census of every OPEN repository in a fleet under one inclusion rule set.
- `rollupFleet`: deterministic aggregation of per-repository census rows into fleet totals.
- `trackMigration`: before/after census pair producing net and gross code-line deltas for a migration.
- `formatReport`: deterministic rendering of a census or migration readout.

## Readout schema

Every readout carries, at minimum: `code_lines`, `comment_lines`, `blank_lines`, `verified_files`, `test_pass_rate`, `starscript_share_pct`, `net_loc_delta`, `gross_loc_added`, and `loc_per_hour` with its time window and clamp stated.

## Reference calculations (Python 3)

Velocity with the zero-duration clamp; gross uses added lines, net subtracts deleted lines:

```python
def compute_loc_velocity(added_lines, deleted_lines, elapsed_sec):
    dt_hours = max(elapsed_sec / 3600.0, 1.0 / 60.0)
    return {
        "gross_loc_per_hr": added_lines / dt_hours,
        "net_loc_delta": added_lines - deleted_lines,
        "churn_ratio": (deleted_lines / added_lines) if added_lines > 0 else 0.0,
    }
```

Starscript share over the four Starscript keys, as a percentage rounded to 2 decimals:

```python
def starscript_share(counts):
    total = sum(counts.values())
    if total == 0:
        return 0.0
    star = sum(counts.get(k, 0) for k in ("uni", "uni.ts", "ss.ts", "starscript"))
    return round(100.0 * star / total, 2)
```

Exact-component skip check for generated/vendored directories:

```python
SKIP_COMPONENTS = {".git", "node_modules", "target", "dist", "__pycache__", "vendor"}

def should_skip_path(rel_path):
    parts = [p for p in rel_path.replace(chr(92), "/").split("/") if p not in ("", ".")]
    return any(part in SKIP_COMPONENTS for part in parts)
```

Numstat summation that skips binary and blank lines (`git log --since="1 hour ago" --numstat` output):

```python
def parse_git_numstat(text):
    added = deleted = 0
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) < 3 or fields[0] == "-" or fields[1] == "-":
            continue
        added += int(fields[0])
        deleted += int(fields[1])
    return (added, deleted)
```
