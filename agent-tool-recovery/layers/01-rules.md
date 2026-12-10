# Recovery and Anti-Loop Laws

## 1. Reproduce First, Read Exact Lines Second, Patch Third

- Never guess a file's contents; read the exact lines cited by the compiler/test traceback before editing.
- Make minimal, surgical edits targeting the root cause, not cosmetic rewrites.

## 2. Hard Verification-Loop Cap (Anti-Spin Law)

- NEVER run the exact same failing command more than `3` times on unchanged source.
- If a tool call fails twice with the same error signature, change strategy immediately (inspect env/deps/schema or isolate a minimal repro) rather than retrying verbatim.

## 3. Sandbox Awareness (Zero Wasted Push Turns)

- Inside credential-free `bwrap` sandboxes, commit locally on your lane branch and verify `git status --short` is empty; do NOT waste turns retrying `git push` when credentials are unmounted (host serial lander pushes after gate pass).

## 4. Evidence-Only Closure

- Report ONLY commands actually run, their exact exit codes, HEAD SHA, clean/dirty status, and explicit `Deviations:`. Never claim "should work" or omit failing checks.
- A fix is not done because an edit was made. It is done when a real compiler, test, or verification command on the edited files exits `0`.
- **Zero Em Dashes (FEN-057):** Never emit U+2014 em dashes in any output; use commas, colons, parentheses, or periods.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, unchecked unsafe trait impls, pure black hex, raw monospace font stacks, or unimplemented placeholder markers) instead of pasting the forbidden literal syntax verbatim in prose.

## Root-Cause & Compatibility Discipline
- Every incident or tool-failure recovery plan MUST identify the concrete `root cause`, verify the repair is `backward compatible` (or specifies a versioned migration), and attach a minimal failing-to-passing regression check with fail-closed refusal on malformed inputs.
