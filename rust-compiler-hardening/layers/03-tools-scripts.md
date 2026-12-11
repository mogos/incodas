# Layer 3: Exact Build Commands and Verification Scripts (Rust Compiler)

## Rule: Serialized, Quiet Cargo Discipline (MANDATORY)
Wrap EVERY cargo invocation in the shared 4-slot build lock so parallel agents never thunder the build cache. Use the lock directory from the environment; slot index is a single digit 0 to 3:

```bash
flock -o "$EMBERFAB_LOCK_DIR/cargo-slot-0.lock" env CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 cargo check -p <crate>
```

- Order is fixed: `cargo check -p <crate>` first for a fast type pass, then `cargo test -p <crate>`, then full workspace gates only at the end.
- `CARGO_BUILD_JOBS=4`, incremental off, and debug info zeroed in both dev and test profiles. Do not add per-invocation overrides that fight the wrapper.
- Verification-loop cap: never rerun the exact same failing command more than 3 times on unchanged source. Fix the root cause, or stop labeled DRAFT with the last exit code stated.

## Ban Scan (must print nothing before commit)
```bash
grep -rnE '\.(unwrap|expect)\(|panic!\(|todo!\(|unimplemented!\(' crates compiler/src --include='*.rs' | grep -v '#\[cfg(test)\]'
grep -rn 'unsafe' crates/*/src/*.rs compiler/src/*.rs
grep -rn $'\xe2\x80\x94' crates compiler/src
wc -l crates/*/src/*.rs compiler/src/*.rs | sort -nr | head -5
```

## Converter-Law Proof Sketch
```bash
# Law 1 idempotence: format twice, diff must be empty
unic fmt in.uni > out1.uni && unic fmt out1.uni > out2.uni && diff out1.uni out2.uni
# Law 3 parity: all targets from both inputs byte-identical
for t in rust c wasm ts; do unic build --target "$t" in.uni > "a.$t"; unic build --target "$t" in.uni.ts > "b.$t"; cmp "a.$t" "b.$t"; done
```

## Dual-Path, Direct ABI, DCE and Oracle Proof Sketch
```bash
# NS-05/D20 falsifiers: insufficient-for-worst-case early-exit succeeds; mid-loop exhaustion stops exactly.
cargo test -p <crate> dual_path_budget   # both named cases must pass
# Direct ABI + DCE: uni_direct_* symbols present, dead tag helpers absent after folding to .tag == K.
nm app | grep -E 'uni_direct_|uni_text_cell|uni_byval_tag_view'
# Differential oracle: optimized form must agree with the UniHir reference on every oracle input.
cargo test -p uni-hir assert_equiv
# Cache hygiene: no absolute worktree path may appear in build.rs cargo:rustc-env lines.
grep -rn 'cargo:rustc-env' crates compiler/src --include='build.rs'
```

## Pre-Commit Exit Checklist
1. Ban scan above prints nothing in production paths.
2. `cargo check` exits 0, targeted `cargo test` exits 0, each wrapped in the flock prefix with its exit code recorded.
3. Diff re-read end to end; files at or under 1,500 LOC; zero orphan modules; zero em dashes.
4. Stage and commit cleanly in one command; `git status --short` is empty at exit; report HEAD SHA, clean state, exact command, exit code, and any deviations.
