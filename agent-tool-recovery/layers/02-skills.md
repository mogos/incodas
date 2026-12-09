# Recovery Skills: FAIL -> DIAGNOSE -> PATCH -> PASS

## FAIL: Capture the exact failure

- Run the failing compiler or test command once and record its exact stdout, stderr, and exit code.
- Note the file paths and line numbers cited in the traceback; those lines are read next, before any edit.

## DIAGNOSE: Read, then isolate the root cause

- Read the exact lines cited by the compiler/test traceback. Never guess a file's contents.
- Form a root-cause hypothesis from that evidence. If the same error signature appears twice, stop retrying verbatim: inspect env/deps/schema or isolate a minimal repro that discriminates between hypotheses.
- Confirm the hypothesis with the minimal repro before patching. A cosmetic rewrite without a confirmed cause is not a diagnosis.

## PATCH: Smallest root-cause edit

- Make one minimal, surgical edit targeting the confirmed root cause.
- Stay inside the owned paths and the scoped task. Do not rewrite unrelated code, rename unrelated symbols, or churn the workspace.
- If the patch does not change the failure signature, return to DIAGNOSE with the new evidence instead of repeating the same command on unchanged source.

## PASS: Verify, then close with evidence

- Re-run the real verification command on the edited files and observe exit code `0`.
- Inside credential-free `bwrap` sandboxes, commit locally on your lane branch and verify `git status --short` is empty. Do not waste turns retrying `git push` when credentials are unmounted; the host serial lander pushes after gate pass.
- Close with an evidence receipt: commands actually run, exact exit codes, HEAD SHA, clean/dirty status, and explicit `Deviations:`. Never claim "should work" or omit failing checks.
