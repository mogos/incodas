# Census and Migration Telemetry Skills

## 1. Census one repository

1. Run `repositoryCensus` over the repository root with the generated/vendored skip set from 01-rules.md applied per exact path component.
2. Record per-file `code`, `comment`, and `blank` lines from the streaming lexer, keeping Starscript (`.uni` / `.uni.ts` / `.ss.ts`) distinct from TypeScript.
3. Record cyclomatic complexity per file alongside the line counts, so a complexity claim always names the files it was measured on.

## 2. Roll up a fleet

1. Run `censusFleet` to census every OPEN repository in scope, then `rollupFleet` to aggregate per-repository results.
2. A fleet total is the sum of repository totals computed under identical inclusion rules. Never mix a census that skipped vendored trees with one that did not.
3. Report per-repository rows plus the rollup, so a single large repository cannot hide inside an unexplained aggregate.

## 3. Track a migration

1. Census the tree before the migration (`before.code_lines`) and after it (`after.code_lines`) with identical rules.
2. Compute `net_loc_delta = after.code_lines - before.code_lines`, gross added lines separately, and `loc_per_hour` from verified deltas over elapsed hours with the `dt_hours = max(dt_s / 3600.0, 1/60)` clamp.
3. Alternatively, derive added lines from `git log --since="1 hour ago" --numstat` on verified commits plus newly verified factory artifacts, skipping binary (`-`/`-`) and blank numstat lines.
4. Pair the migration readout with `verified_files`, `test_pass_rate`, and `starscript_share_pct` before drawing any productivity conclusion.

## 4. Format the report

- Use `formatReport` to emit one deterministic report per census or migration: sorted rows, explicit window and clamp, net and gross deltas stated separately, and the verification coupling fields always present.
