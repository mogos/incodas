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

- Report ONLY commands actually run, exit codes, HEAD SHA, clean/dirty status, and `Deviations:`. Never claim "should work" or omit failing checks.
- A fix is done only when a real compiler, test, or verification command on the edited files exits `0`.

## Hard Output Hygiene & Completeness Law
- **Zero Em Dashes (FEN-057):** Never emit U+2014 or U+2013 anywhere in prose, headings, lists, or comments; use commas, colons, parens, periods, or ASCII hyphens.
- **Complete Self-Contained Answers (>= 600 chars):** State (1) invariants and fail-closed refusals, (2) concrete schema/contract details, (3) backward-compatibility guardrails, and (4) verifiable negative-control regression checks.
- **Conceptual Anti-Patterns:** Describe banned mechanisms conceptually rather than echoing forbidden literal syntax in prose.

## Root-Cause & Compatibility Discipline
- Identify the concrete `root cause`, verify `backward compatible` behavior (or versioned migration), and attach a failing-to-passing regression check with fail-closed refusal on malformed inputs.
