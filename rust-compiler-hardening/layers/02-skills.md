# Layer 2: Compressed Skills and Decision Procedures (Rust Compiler)

## Procedure A: Error Handling Decision Tree
- Input comes from a parser, lexer, file, or user: return `Result` with a spanned diagnostic. Convert leaf errors with `map_err` into one crate error enum; implement `From` once, then use `?`.
- A value is missing because an optional field was absent: use `Option` combinators (`ok_or`, `ok_or_else`, `let Some(x) = ... else { return Err(...) }`). Never index blindly and never unwrap an `Option` that user input controls.
- An invariant is violated by our own construction bug: still return a typed error carrying the span and invariant name. Internally impossible is not a license to panic; the diagnostic is how the next engineer finds the bug.
- Truly unreachable in type terms (exhaustive enum already handled): prefer a wildcard arm returning `Diag::unsupported`, not `unreachable!()` in a production path.

## Procedure B: Adding or Changing a Lowering Construct
1. Locate the frozen CST node in `crates/uni-syntax/src/cst_types.rs`. If the node is missing, extend the shared type there; never fork a local copy.
2. Extend the lowering to canonical `.uni.ts` text and emit the matching `SpanMap` entries in the same change. Span entries are lossless: every output byte range maps back to exactly one input range.
3. Run the raw-text passes only after lowering completes. Keep pass order in `compiler/src/lib.rs` unchanged unless the change is explicitly a pass-order change.
4. Prove the three converter laws: format twice (idempotence), compare span-less core shape after stem mapping and alpha-normalization, build all four targets from both `.uni` and `.uni.ts` inputs and diff.

## Procedure C: Diagnostic and Span Remapping
- Build diagnostics against source spans at the point of failure, before any text rewriting.
- After lowering, remap every diagnostic through `SpanMap` so the user sees `foo.uni:line:col` in original source coordinates.
- Regression test: one fixture per diagnostic kind asserting the exact remapped `line:col`, not a substring match.

## Procedure D: Refactor Under the LOC and Orphan Rules
- If a file approaches 1,500 LOC, split by cohesive responsibility (lexer, lowering, emit, diag) into sibling modules wired from the crate root in the same commit.
- After any move, grep for the old path and confirm zero orphan modules and zero dead files remain. A moved-but-unwired module is a failed refactor.
- Keep public surface identical unless the task says otherwise; behavior preservation is proven by the existing test suite plus the converter-law checks.

## Procedure E: Dual-Path Budget Emit (NS-05/D20)
1. Compute `worst_case` from the loop bound and per-step cost; never charge it unconditionally before the loop.
2. Emit `if (uni_app_steps(c, worst_case)) { fast unbranched loop; } else { exact step-by-step metered fallback; }` so early-break and early-return paths pay only for steps taken.
3. Add both falsifiers: insufficient-for-worst-case but sufficient-for-early-exit (fallback succeeds), and mid-loop exhaustion (stops at the exact metered step).
4. Emit the typed `uni_direct_<name>` C entrypoint on the same change; after tag comparisons fold to integer `.tag == K`, delete the then-dead `uni_text_cell` / `uni_byval_tag_view` calls and prove their symbols absent.
5. Run the pass against the `UniHir` oracle (`crates/uni-hir/src/interp.rs` `assert_equiv`) and keep `build.rs` free of absolute worktree paths in `cargo:rustc-env`.
