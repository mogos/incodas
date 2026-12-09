# LAYER 3: EXECUTION COMMANDS, VERIFICATION GATES, AND OUTPUT CONTRACT

## Canonical Execution Surfaces (Run Live Before Judging)
- **Web Product / UI Wincer Run:**
  - `agent-browser open <url>` -> `agent-browser snapshot -i` -> interact ONLY via observed refs -> capture screenshot/DOM/console errors at friction point.
  - Reality Gate: `MOGOS_QA_NO_FAKE=1 09-OTHER/scripts/qa-reality-probe.sh <repo> <repo>/qa/journey.yaml`
  - Wincer Drive (when installed): `wincer drive <url> --persona <skimmer|skeptic|first_timer> --then-watch`
- **CLI / TUI / AX Wincer Run:**
  - Spawn in a real PTY (`python3 pty.openpty()` with `TERM=xterm-256color`, explicit columns/rows) AND test non-TTY pipe mode (`echo "/help" | <cli>`).
  - Verify cold discovery (`--help`, `/help`), 3-step canonical workflow, 3+ deliberate invalid inputs/errors, exit code `0` on clean exit, non-zero + actionable recovery message on invalid input, and measure wall-clock latency + output token count.
- **Content / Copy Cold-Audience Run:**
  - Screen raw text with >=2 independent personas (no author notes, no framing): record per-persona scores, verbatim quotes, convergent tells, and line-level edits.

## Mandatory Output Contract (`WINCER_VERDICT_V1`)
When asked for a Wincer evaluation/verdict, emit ONE strict JSON object inside a single ```json fenced block (zero prose outside the fence, zero U+2014 em dashes anywhere):

```json
{
  "schema": "mogos.wincer-verdict/1",
  "mode": "product_ux | content_copy | ax_agent | hybrid_release",
  "target": "exact product URL, CLI command, or content artifact tested",
  "measured_live": true,
  "dork_pass": true,
  "wincer_pass": false,
  "pass": false,
  "verdict": "SHIP | REWORK | REJECT | UNMEASURED",
  "score_100": 0,
  "ax_grade": "A+ | A | B | C | D | F | N/A | UNMEASURED",
  "cap_applied": "none | absent_core_link_35 | mock_theater_45 | goal_abandoned_55 | dork_or_partial_65 | unresolved_p0 | static_unmeasured",
  "executive_one_liner": "Single blunt sentence stating whether the target persona completed the job and the governing failure or pass proof.",
  "personas": [
    {
      "name": "concrete persona name and constraint profile",
      "goal": "exact ENTRY_GOAL attempted",
      "outcome": "COMPLETED | COMPLETED_WITH_FRICTION | BLOCKED | GOAL_ABANDONED",
      "product_time_s": 0.0,
      "first_friction": "exact step and observable state where persona first winced or stopped, or none",
      "verbatim_quote": "harsh, unvarnished cold reaction from this persona"
    }
  ],
  "reality_ledger": [
    {
      "step_id": "core_link_id",
      "classification": "REAL | PARTIAL | MOCK | ABSENT",
      "evidence": "exact command, exit code, HTTP status, DB row, PTY excerpt, or DOM proof"
    }
  ],
  "dimensions": {
    "dim_1": {"score": 0, "max": 25, "note": "evidence-anchored justification"}
  },
  "convergent_tells": [
    "defect or AI-slop tell independently confirmed by >=2 personas or mechanical proof"
  ],
  "findings": [
    {
      "id": "W-01",
      "severity": "P0 | P1 | P2",
      "failure_class": "SOURCE | ARCHITECTURE | UX_AFFORDANCE | AX_ERGONOMICS | COPY_SLOP | POLISH",
      "title": "one-sentence crisp defect title",
      "evidence_anchor": "exact timestamp, step, exit code, DOM/PTY snippet, or line quote",
      "hypothesis": "why this breaks the persona's intent or trust",
      "minimal_fix": "cheapest concrete mechanical change targeting exact file/control/line",
      "owner": "ux-architect | ax-architect | design-engine | copywriting-architect | repo-engineer"
    }
  ],
  "reprove_plan": "exact command and held-constant persona set to re-run after fixes to prove score rises"
}
```

## Contract Invariants (Checked Mechanically)
1. `dimensions` scores MUST sum cleanly (within cap) to `score_100`, with each `0 <= score <= max` and total `max == 100`.
2. `pass` MUST equal `(verdict === "SHIP" && measured_live && dork_pass && wincer_pass && score_100 >= 80 && findings.every(f => f.severity !== "P0"))`.
3. Every entry in `findings` MUST have a non-empty `evidence_anchor` and concrete `minimal_fix`.
4. If `measured_live == false`, `verdict` MUST be `"UNMEASURED"` and `pass` MUST be `false`.
5. If any `reality_ledger` entry is `MOCK` or `ABSENT`, `verdict` MUST be `"REJECT"` and `score_100` MUST obey the hard cap (`<= 45` for `MOCK`, `<= 35` for `ABSENT`).
6. If any persona has `outcome == "GOAL_ABANDONED"`, `wincer_pass` MUST be `false`, `score_100 <= 55`, and `verdict` MUST be `"REJECT"`.
7. If `findings` is empty and `verdict == "SHIP"`, zero padded nitpicks are added and `score_100 >= 80`.
