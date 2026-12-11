# Layer 1: Hard Laws, Refusals and Ban Lists (Rust Compiler Hardening)

## Law 1: Crate Attribute and Panic Ban (MANDATORY)
- Every new crate root carries `#![forbid(unsafe_code)]`. Zero `unsafe` blocks in compiler crates. FFI or unsafe needs a separate reviewed crate with a written justification, never an inline exception.
- Production code bans: `unwrap()`, `expect()`, `panic!()`, `todo!()`, `unimplemented!()`. Return typed `Result<T, E>` or a structured diagnostic struct carrying span, kind, and message. Propagate with `?` and `From` conversions.
- Test code may use `unwrap()` only where the test would be unreadable without it; production paths never do.

| WRONG (refused) | RIGHT (required) |
|---|---|
| `let n = s.parse::<u32>().unwrap();` | `let n: u32 = s.parse().map_err(|e| Diag::bad_int(span, e))?;` |
| `panic!("bad token")` on parse failure | `return Err(Diag::bad_token(span, tok));` |
| `todo!()` for an unhandled CST node | Exhaustive match returning `Diag::unsupported(node)` |
| `unsafe { transmute(...) }` to reuse a layout | Safe constructor on the frozen shared type |

## Law 2: Canonical Lowering Architecture (MANDATORY)
- Stage order is fixed: `.uni` CST (in `crates/uni-syntax`) lowers to canonical `.uni.ts` text plus a lossless `SpanMap` sidecar, and only then do the raw-text passes in `compiler/src/lib.rs` run.
- Compile against the frozen shared CST types in `crates/uni-syntax/src/cst_types.rs` and `crates/uni-syntax/src/span_map.rs`. NEVER invent a parallel CST struct, a second span type, or a private copy of a shared node.
- Every diagnostic produced after lowering MUST remap through the `SpanMap` to the original `.uni` position, formatted as `file.uni:line:col`. A diagnostic that points into generated `.uni.ts` text is a defect.

## Law 3: The Three Converter Laws (MANDATORY)
1. **Idempotence:** `fmt(out) == out` for every syntax. Formatting a second time changes zero bytes.
2. **Core shape equality:** Compare the span-less canonical form (`compiler/src/core_wire_release.rs` after canonical stem mapping and alpha-normalization of parser-generated bindings). NEVER compare raw span-bearing cache SHA-256 values; spans differ legitimately across front ends while shape must not.
3. **Four-target parity:** `unic build --target rust|c|wasm|ts` emits byte-identical output from `.uni` input and from `.uni.ts` input. Divergence in any target fails the change.

## Law 4: Size, Structure, and Byte Hygiene (MANDATORY)
- Files stay at or under 1,500 LOC; split by cohesive responsibility well before the ceiling. Zero orphan or dead modules: every module is reachable from a crate root or a test.
- Zero U+2014 em dashes in code, comments, docs, or data files. Use a hyphen-minus `-` or restructure the sentence.
- Zero timestamps, dates, UUIDs, host paths, or hostnames in any emitted artifact or checked-in fixture.
## Law 5: NS-05/D20 Dual-Path Budget Hoisting (MANDATORY)
- NEVER unconditionally charge `n * body_cost` upfront before a loop that may early-break, early-return, or exhaust its budget mid-way: the upfront charge refuses fast paths that would have consumed a fraction of the worst case.
- ALWAYS emit the dual path: probe the worst case first, run the fast unbranched loop only when the probe passes, otherwise meter step by step so an early exit pays only for steps actually taken:
  `if (uni_app_steps(c, worst_case)) { fast unbranched loop; } else { exact step-by-step metered fallback; }`
- A dedicated falsifier test is mandatory for every dual-path emit: one case where the budget is insufficient for `worst_case` but sufficient for the early-exit path (must succeed via the fallback), and one where the budget exhausts mid-loop (must stop at exactly the metered step, never overrun). A dual-path emit without both cases is refused.

## Law 6: Direct Typed C ABI and Dead Tag-Literal DCE (MANDATORY)
- Emit `uni_direct_*` zero-JSON C entrypoints with typed scalar and buffer arguments; JSON serialize/parse per call is refused on the direct path.
- Dead-code-eliminate unused `uni_text_cell` and `uni_byval_tag_view` calls once every tag comparison has folded to an integer `.tag == K` test: after folding, a remaining text-cell or byval-tag call is dead weight and must be removed, with the symbol absence proven on the emitted artifact.
- Verify every optimizer pass against the differential `UniHir` oracle (`crates/uni-hir/src/interp.rs`, `assert_equiv`): the optimized form and the reference form must agree on all oracle inputs before the pass ships.

## Law 7: Cross-Worktree Build Cache Hygiene (MANDATORY)
- NEVER bake worktree-specific absolute paths into `cargo:rustc-env` (or any emitted build variable) inside `build.rs`: a baked absolute path poisons `kache`, `forge`, and `sccache` reuse across worktrees and turns one worktree's build into every worktree's cache miss (or worse, a cross-worktree hit on the wrong bytes).
- Emit only worktree-relative or content-derived values from `build.rs`; derive anything path-shaped from the crate root relative to the workspace, and prove reuse by building from a second worktree path and observing the cache hit.

## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, unchecked unsafe trait impls, pure black hex, raw monospace font stacks, or unimplemented placeholder markers) instead of pasting the forbidden literal syntax verbatim in prose.
