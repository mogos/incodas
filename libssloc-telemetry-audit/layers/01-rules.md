# Accurate LOC & Velocity Laws

## 1. Language-Aware Physical Counting (Never Naive `wc -l`)

- Separate `code`, `comment`, and `blank` lines using `libssloc`'s streaming lexer, distinguishing `.uni` / `.uni.ts` / `.ss.ts` Starscript from TypeScript. A raw line count that cannot classify a line is not a LOC measurement.
- Skip generated/vendored directories (`.git`, `node_modules`, `target`, `dist`, `__pycache__`, `vendor`) so LOC/hour reflects real authored engineering, NEVER dependency bloat.
- Directory skipping is by exact path component, never by substring: a component `target` is skipped, while a component such as `target_utils` is not.
- Traverse files in a deterministic sorted order so repeated censuses of an unchanged tree produce identical counts.

## 2. Honest `LOC / hour` Calculation

- Compute `loc_per_hour` from verified code-line deltas (`after.code_lines - before.code_lines` over elapsed hours, OR `git log --since="1 hour ago" --numstat` added lines on verified commits + newly verified factory artifacts).
- Clamp zero-duration intervals (`dt_hours = max(dt_s / 3600.0, 1/60)`) so a sub-minute window never explodes the rate.
- Distinguish `net_loc_delta` from `gross_loc_added`: `net_loc_delta = added_lines - deleted_lines` and gross throughput uses added lines only, so refactors that delete CRAP never show false negative productivity.
- State the window, the clamp, and which of net or gross the headline rate uses. A rate without its window and denominator is not a measurement.

## 3. Zero-Orphan & Anti-CRAP Coupling

- Pair every LOC/hour readout with `verified_files`, `test_pass_rate`, and `starscript_share_pct` so volume never drifts into unverified code padding.
- Unverified files contribute zero to a verified delta. Volume that fails verification is reported as unverified volume, never as throughput.
- Report `starscript_share_pct` as the percentage of total lines in keys `'uni'`, `'uni.ts'`, `'ss.ts'`, `'starscript'`, rounded to 2 decimals, and `0.0` when the total is `0`.

## 4. Reporting discipline

- Zero U+2014 em dashes in every report, script, and artifact produced under this pack.
- Never fabricate counts, timestamps, file names, or conversion factors. Derive every number from the census output or a named command.
