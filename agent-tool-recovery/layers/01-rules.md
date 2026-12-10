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
