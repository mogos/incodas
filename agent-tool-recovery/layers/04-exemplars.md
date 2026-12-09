# Exemplar Patterns: Wrong -> Right

## Pattern 1: Guess the file vs read the cited lines

- WRONG: Edit a file from memory because the traceback mentions it, then discover the patch landed on wrong content.
- RIGHT: Read the exact lines cited by the compiler/test traceback first, then make a minimal, surgical edit targeting the root cause.

## Pattern 2: Spin on the same command vs break the loop

- WRONG: Re-run the identical failing command four or more times on unchanged source, hoping for a different result.
- RIGHT: NEVER run the exact same failing command more than `3` times on unchanged source. If a tool call fails twice with the same error signature, change strategy immediately: inspect env/deps/schema or isolate a minimal repro.

## Pattern 3: Push from a credential-free sandbox vs commit locally

- WRONG: Spend turns retrying `git push` inside a credential-free `bwrap` sandbox where credentials are unmounted.
- RIGHT: Commit locally on your lane branch, verify `git status --short` is empty, and let the host serial lander push after gate pass.

## Pattern 4: Claim success vs evidence-only closure

- WRONG: Report that a fix "should work" after making an edit, without running the real verification command.
- RIGHT: Report ONLY commands actually run, their exact exit codes, HEAD SHA, clean/dirty status, and explicit `Deviations:`. Never claim "should work" or omit failing checks.

## Pattern 5: Cosmetic rewrite vs root-cause patch

- WRONG: Rewrite a whole module cosmetically when one line causes the failure, creating unrelated churn and new breakage.
- RIGHT: Confirm the root cause with evidence, apply the smallest edit that removes it, and prove PASS by re-running the real compiler/test command to exit code `0`.
