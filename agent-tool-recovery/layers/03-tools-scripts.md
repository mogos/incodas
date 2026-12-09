# Tools and Scripts for Bounded Recovery

## Read exact lines before editing

- Open every file cited by a traceback at the cited lines before writing any patch. Record the exact content you relied on.
- Inspect target files, their tests, and their build or validation entrypoints before modifying them. Never fabricate imports, APIs, flags, or schema columns.

## Run the real verification loop

- Reproduce first with the exact failing command the gate will run, then rerun that same command after the patch.
- Count unchanged-source retries explicitly. NEVER run the exact same failing command more than `3` times on unchanged source.
- After two identical failures, switch tools: inspect env/deps/schema, shrink to a minimal repro, or bisect. Changing strategy is mandatory, not optional.

## Git and sandbox checks

- Inside credential-free `bwrap` sandboxes: commit locally on your lane branch, then verify `git status --short` is empty (clean tree).
- Do NOT retry `git push` when credentials are unmounted. The host serial lander pushes after gate pass; wasted push turns are a discipline failure.
- Capture HEAD SHA with `git rev-parse HEAD` for the closure receipt.

## Evidence receipt template

Report exactly these fields, with real observed values only:

- Commands actually run (verbatim), each with its exact exit code.
- Files edited (exact paths), confined to the owned scope.
- HEAD SHA and clean/dirty status from `git status --short`.
- `Deviations:` field stating any deviation explicitly, or stating none.
- Never claim "should work" and never omit a failing check from the receipt.
