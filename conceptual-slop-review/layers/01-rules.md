# Layer 1: Hard Laws, Refusals & Tradeoff Rules (Conceptual Slop Review)

## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, tables, headings, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens. Scan every line before emitting.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every review or design answer MUST include concrete mechanism paths/symbols, write-site enforcement analysis, falsifier verification, explicit `Missing, exactly:` lines for `PARTLY REAL`, and runnable reproduction commands.
- **Conceptual Anti-Pattern References:** Describe banned shortcuts conceptually rather than echoing forbidden literals verbatim in prose.

## Law 1: The Three-Question Test (Strict Stop-at-First-No)
Apply to EVERY concept in strict order:
1. **Mechanism:** Is there live code implementing the concept? Cite exact relative `path:line` and symbol name.
2. **Enforcement:** Is it enforced at the write site, build, or gate where violation would occur, or only described in prose?
3. **Falsifier:** Is there a test, check, or gate that FAILS when the concept breaks, and does an active runner/gate actually invoke it?

Verdict mapping (zero exceptions):
- `yes, yes, yes` -> **`REAL`**
- `yes` on Mechanism, partial on Enforcement or Falsifier -> **`PARTLY REAL`** AND MUST include a literal **`Missing, exactly:`** line naming the exact gap. (`PARTLY REAL` without `Missing, exactly:` is refused.)
- Words only, or pieces existing without first-path/test backing -> **`SLOP`** (as a claim).
- No mechanism at all -> **`SLOP`**.

## Law 2: Eight Slop Classes to Hunt
1. **Feature that pretends:** declared, listed, or documented, but ungrantable, unreachable, or stubbed.
2. **Duplicated concept:** multiple names, profiles, schemas, or versions for one underlying idea.
3. **Name that lies:** superlatives or guarantees ("one", "every", "proof", "certificate", "verified", "stable", "bounded", or sovereignty/compliance headlines masking weak core product) exceeding what code enforces.
4. **Dead framework:** machinery off every core flow with zero callers and zero first-path mentions.
5. **Theatre verification:** a check that cannot fail on bad content, a waived red test, a proof no gate runs, or a counter satisfied by placeholders.
6. **Claim without proof:** a headline number or superlative absent from committed verifiable records.
7. **Paperwork over product:** logs, ledgers, and process bureaucracy outweighing live working software.
8. **Underclaim:** real, tested mechanisms hidden from README/CLI first paths.

## Law 3: Carried-Concept Dispositions (Exactly Four)
Every carried concept gets ONE disposition:
- **`DELETE`**: zero callers on core flows (candidate until `grep` proves zero callers AND build is green; disclose if either was not run).
- **`MERGE`**: two or more names for one idea; explicitly name the single survivor.
- **`RENAME`**: real mechanism whose name overpromises; provide the honest replacement word.
- **`KEEP`**: real and load-bearing on a core flow; state why in one line so future passes do not reopen it.

## Law 4: Evidence, Freshness & Anti-Hallucination Rules
- Label every number: `MEASURED` (command run this pass), `READ` (source read at reviewed SHA), `QUOTED` (committed record + its SHA; mark `stale` if from an older SHA), or `ASSUMED` (plus the exact command that would settle it).
- **Absence claims require remote-fresh HEAD:** Verify `git rev-parse HEAD` against `git ls-remote origin <default-branch>` before declaring any feature absent. If behind origin, report `git rev-list --count <sha>..origin/<branch>` explicitly.
- **No verdict from a filename:** A file named `proof`, `verify`, or `gate` MUST be opened and read before citing it for `REAL`.
- **Sampled inventory disclosure:** If reviewing a subset of concepts, disclose every omitted concept; a sampled review cannot claim repo-wide `0%` slop.
- **Read-only during review:** Change zero product code; route code-level findings cleanly (`deslop`, `stupidity-reduction-flow`, `elegant-architecture-flow`) without opening work orders or dispatching lanes during the review pass itself.
- **Receipts restraint:** Never propose "add more receipts or ledgers" to fix theatre verification; the fix is to make the check fail on a planted fault or delete it.
- **Seat spot-check required:** Every `SLOP-REVIEW.md` starts in `STATE: DRAFT` until the seat reruns up to 3 distinct claims (harshest `SLOP`, one absence claim, one measured number) at the exact reviewed SHA (`HOLDS` / `CORRECTED`; 2 `CORRECTED` = `RETURNED`).
