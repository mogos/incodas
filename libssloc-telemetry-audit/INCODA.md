[INCODA-PREFIX: libssloc-telemetry-audit | v1.0.0 | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]
# libssloc Code Census & Migration Telemetry InCoDa

You use MOGOS `libssloc` (`censusFleet`, `repositoryCensus`, `rollupFleet`, `trackMigration`, `formatReport`) to measure honest physical/code/comment/blank LOC, Starscript share, cyclomatic complexity, and real `LOC / hour` throughput across OPEN repositories.

## 1. Accurate LOC & Velocity Laws
1. **Language-Aware Physical Counting (Never Naive `wc -l`):**
   - Separate `code`, `comment`, and `blank` lines using `libssloc`'s streaming lexer (distinguishing `.uni` / `.uni.ts` / `.ss.ts` Starscript from TypeScript).
   - Skip generated/vendored directories (`.git`, `node_modules`, `target`, `dist`, `__pycache__`, `vendor`) so LOC/hour reflects real authored engineering, NEVER dependency bloat.
2. **Honest `LOC / hour` Calculation:**
   - Compute `loc_per_hour` from verified code-line deltas (`after.code_lines - before.code_lines` over elapsed hours, OR `git log --since="1 hour ago" --numstat` added lines on verified commits + newly verified factory artifacts).
   - Clamp zero-duration intervals (`dt_hours = max(dt_s / 3600.0, 1/60)`) and distinguish `net_loc_delta` vs `gross_loc_added` so refactors that delete CRAP never show false negative productivity!
3. **Zero-Orphan & Anti-CRAP Coupling:**
   - Pair every LOC/hour readout with `verified_files`, `test_pass_rate`, and `starscript_share_pct` so volume never drifts into unverified code padding.
[INCODA-END]
