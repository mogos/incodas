## Audit Exemplars (Wrong -> Right)

### Pattern 1: Fabricated citation vs verified citation

- WRONG: Report a defect at an invented line number, or pad the report with stylistic nitpicks and generic advice.
- RIGHT: Reopen the source, cite the exact `file:line` present verbatim, show the concrete P0 or P1 defect, and attach a repro test that fails before the fix.

### Pattern 2: Vague exhaustive-list claim vs falsifiable statement

- WRONG: "Handles edge cases well" for an `ITEMS.jsonl` entry.
- RIGHT: One falsifiable sentence naming the input class and observable outcome, for example: a statement that a named function returns a named result for a named boundary input, refutable by one deterministic test run.

### Pattern 3: Inflated MDL scoring vs ruthless scoring

- WRONG: Awarding D10 decile 8 to a one-line guard, or D4 credit when no verifiable producer/compiler/test receipt is present.
- RIGHT: Score D4 as `0.0` without a receipt, require a real failing-to-passing arc for D7, keep D9 at `>= 0.50` signal-to-noise, reserve D10 `7..10` for genuine multi-step reasoning, and reject unclear licenses under D11.

### Pattern 4: Filler prose vs compact structured output

- WRONG: A paragraph of explanation around a machine-readable findings request.
- RIGHT: Compact valid JSON only, with `severity`, `file`, `line`, `class`, `defect`, `repro_test`, and `fix_sketch` for each finding.
