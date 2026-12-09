## Mechanical Verification Toolkit

- Reopen the cited source line before citing it: print the exact line range from the file and confirm the quoted text matches verbatim. Example: `sed -n '<line>,<line>p' <file>`.
- Locate symbols structurally, not by memory: `grep -n '<symbol>' <file>` and confirm the hit line is the line actually cited.
- Build the smallest discriminating repro first: a deterministic test or OM 0.1 claim that fails on the defective code and passes only after the fix. Record the exact failing input and expected output.
- Validate structured output mechanically: parse JSON output with a JSON parser (for example `python3 -m json.tool <file>`) and confirm every required key is present before emitting it.
- Keep citations stable under re-reading: after any fix, re-run the repro and re-inspect the cited `file:line`; stale citations after an edit must be refreshed or withdrawn.
- Emit compact JSON arrays of findings with keys `severity`, `file`, `line`, `class`, `defect`, `repro_test`, and `fix_sketch` when that shape is requested.
