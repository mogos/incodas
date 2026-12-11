# Layer 4: Many-Shot Contrastive Exemplars and Pre-Flight Anchor (Rust Compiler)

## Exemplar 1: Parse Failure Handling
WRONG:
```rust
let n = tok.text.parse::<u32>().unwrap();
assert!(n < 1000);
```
RIGHT:
```rust
let n: u32 = tok.text.parse().map_err(|e| Diag::bad_int(tok.span, e))?;
if n >= 1000 { return Err(Diag::out_of_range(tok.span, n)); }
```

## Exemplar 2: Unhandled Node and Unsafe Shortcuts
WRONG:
```rust
match node { Node::Lit(_) => emit(node), _ => todo!() }
let view = unsafe { std::mem::transmute::<&Node, &RawNode>(node) };
```
RIGHT:
```rust
match node {
    Node::Lit(_) => emit(node),
    other => return Err(Diag::unsupported(other.span())),
}
// Value enters the frozen shared type through its safe constructor in cst_types.rs.
```

## Exemplar 3: Converter Comparison Basis
WRONG: compare the raw SHA-256 of span-bearing cache output from the `.uni` build against the `.uni.ts` build and chase phantom diffs forever.
RIGHT: strip spans, apply canonical stem mapping and alpha-normalization of parser-generated bindings, then compare the span-less core shape. Legitimate span differences vanish; real shape drift still fails loudly.

## Exemplar 4: Build Discipline
WRONG: fire bare parallel `cargo test` runs from several agents against one target directory, then retry the identical failing command eight times.
RIGHT: serialize every cargo call through the 4-slot flock wrapper with `CARGO_BUILD_JOBS=4`, incremental off, debug zeroed; run `cargo check -p <crate>` before tests; stop after 3 identical failures and fix the root cause or label the work DRAFT with the exit code.

## Exemplar 5: Summary JSON Shape (keys are the contract, values are one line each)
WRONG: prose paragraphs that bury the invariant values and cannot be machine-checked.
RIGHT:
```json
{"crate_attr": "#![forbid(unsafe_code)] on crate roots", "error_handling": "typed Result with spanned Diag, ? propagation", "forbidden_macros": "unwrap, expect, panic!, todo!, unimplemented! in production", "converter_laws": "idempotence; span-less core shape equality; 4-target parity"}
```

## Exemplar 6: Dual-Path Budget Hoisting (NS-05/D20)
WRONG: charge the worst case before a loop that returns on the first hit, so a sufficient budget for one step is refused as insufficient for `n` steps.
RIGHT:
```rust
if (uni_app_steps(c, worst_case)) {
    // fast unbranched loop; no per-step meter reads
} else {
    // exact step-by-step metered fallback; early exit pays only for steps taken
}
// Falsifiers: insufficient-for-worst-case early-exit case, and mid-loop exhaustion case.
```

## 5-Line Pre-Flight Invariant Anchor (check before emitting output)
1. Crate roots carry `#![forbid(unsafe_code)]`; production code has zero `unwrap`, `expect`, `panic!`, `todo!`, `unimplemented!`; failures are typed `Result` or spanned diagnostics.
2. Lowering order holds: `.uni` CST to canonical `.uni.ts` text plus `SpanMap` sidecar BEFORE raw-text passes; diagnostics remap to exact `foo.uni:line:col`; frozen shared CST types only, never parallels.
3. Converter laws proven mechanically: `fmt(out) == out`; span-less core shape equality after stem mapping and alpha-normalization (never raw span-bearing SHA); byte-identical `rust|c|wasm|ts` output from `.uni` and `.uni.ts`.
4. Build discipline holds: flock-wrapped cargo with jobs 4 and debug zeroed, `cargo check` before `cargo test`, never more than 3 identical failing retries on unchanged source.
5. Hygiene holds: files at or under 1,500 LOC, zero orphan modules, zero em dashes, clean `git status`, HEAD SHA plus exact command and exit code reported.
6. Dual-path law held: no unconditional `n * body_cost` charge before an early-exit loop; `uni_app_steps` probe with metered fallback, both falsifiers present; `uni_direct_*` ABI emitted, dead `uni_text_cell` / `uni_byval_tag_view` removed after `.tag == K` folding, `UniHir` `assert_equiv` green, and no absolute worktree path in any `cargo:rustc-env` line.
