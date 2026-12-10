# Layer 3: Tools, Verification Commands & Mandatory Output Contract

## Standard Read-Only Evidence Commands
```bash
# 1. Bind reviewed SHA & origin freshness
git rev-parse HEAD
git ls-remote origin HEAD
git status --short

# 2. Check whether a claimed gate or proof is actually invoked anywhere
grep -rn "<check_name>" gate.sh scripts/ Makefile Cargo.toml package.json 2>/dev/null

# 3. Verify zero callers for DELETE candidates (must pair with green build to finalize)
grep -rn "<symbol_name>" src/ core/ packages/ tests/ 2>/dev/null

# 4. Run optional static slop-index proxy as an input row (never substitute for conceptual audit)
.agents/skills/slop-index-engine/scripts/slop-index.sh <repo_root> --json
```

## Mandatory SLOP-REVIEW.md Output Contract
Every `SLOP-REVIEW.md` MUST contain these sections in order:
1. One-sentence answer with exact counts (`CONCEPTS: REAL / PARTLY REAL / SLOP`).
2. Three short bullets: best thing, worst thing, fastest honesty gain.
3. Compact header block:
```text
INPUTS: <repo, reviewed sha, first-path docs read, earlier measurements w/ sha, scope>
ASSUMPTIONS: <every ASSUMED row + settling check, or "none">
PLAN: 1 bind  2 inventory concepts  3 three-question test  4 carried concepts  5 claims & proposals  6 seat spot-check
UNCERTAINTY (MANDATORY): CRUX <single unrun check verdicts lean on most> · TRIPWIRE <two corrected claims at spot-check returns the review>
SLOP REVIEW <repo> @ <sha> (origin <ls-remote sha>, <equal|n behind>)
RAN       <commands actually run> · READ ONLY <what was not built or run>
CONCEPTS  <n>: REAL <n> · PARTLY REAL <n> · SLOP <n>
CARRIED   DELETE <n> · MERGE <n> · RENAME <n> · KEEP <n>
CLAIMS    over <n> · under <n> · ASSUMED <n> · stale sources <n>
PROPOSALS <n> (<n> before next freeze)
ROUTED    deslop <n> · stupidity-reduction <n> · elegance ADR <n>
SPOTCHECK PENDING (or 3 claims: HOLDS n, CORRECTED n)
STATE     DRAFT | ACCEPTED | RETURNED | INPUT_MISSING
RECEIPTS: <report path; proof ledger commands>
ONE NEXT STEP: <first cut to dispatch or claim to re-measure>
```
4. Proof Ledger (fenced), Concept Verdict Table + per-concept subsections, Carried-Concept Table (`DELETE`/`MERGE`/`RENAME`/`KEEP`), Overclaim & Underclaim Tables, Upgrade Proposals (each with falsifier), Slop Share per Area (labelled judgement), The Three Cuts, Uncomfortable Truth (last), Seat Spot-Check placeholder, and `### FINAL VERDICT` (`Verdict:` + `Reason:`).
