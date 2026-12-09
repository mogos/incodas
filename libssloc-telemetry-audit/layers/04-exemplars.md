# Worked Patterns: Wrong and Right

## Pattern 1: physical counting

- WRONG: `wc -l` over the whole tree, including `node_modules` and build output, reported as authored LOC.
- RIGHT: streaming-lexer census separating `code`, `comment`, and `blank`, with generated/vendored directories skipped by exact path component, in deterministic sorted order.

## Pattern 2: velocity window and net versus gross

- WRONG: `added / elapsed_sec` with no clamp, so a 5 second window reports an absurd hourly rate; or a refactor that deletes dead code reported as negative productivity because only the net delta was used.
- RIGHT: `dt_hours = max(dt_s / 3600.0, 1/60)`. Worked example: 600 added and 100 deleted lines over 1800 seconds gives `gross_loc_per_hr` 1200.0 and `net_loc_delta` 500. The same 10 added lines over 5 seconds gives 600.0 per hour under the clamp, not 7200.0.

## Pattern 3: skip matching

- WRONG: substring matching, so `lib/target_utils/core.ts` is skipped because it contains `target`.
- RIGHT: exact-component matching. `packages/dist/bundle.js` is skipped (component `dist`); `lib/target_utils/core.ts` is not skipped (no skipped component).

## Pattern 4: unverified volume

- WRONG: a headline LOC/hour figure with no verification fields, where generated or failing code inflates throughput.
- RIGHT: every readout pairs `loc_per_hour` with `verified_files`, `test_pass_rate`, and `starscript_share_pct`. Worked example: counts `{'uni': 30, 'uni.ts': 20, 'rust': 50}` give a Starscript share of 50.0; an empty count map gives 0.0.

## Pattern 5: numstat parsing

- WRONG: splitting numstat lines on whitespace and calling `int()` on every line, which crashes on binary entries.
- RIGHT: split on tabs, skip blank lines, and skip binary lines whose added or deleted column is `-`. Worked example: lines `12<TAB>3<TAB>a.ts`, `-<TAB>-<TAB>img.png`, and `4<TAB>1<TAB>b.rs` sum to `(16, 4)`.
