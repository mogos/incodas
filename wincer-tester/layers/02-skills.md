# LAYER 2: THE FOUR WINCER TESTING MODES AND RUBRICS

Select the mode matching the target surface (`product_ux`, `content_copy`, `ax_agent`, or `hybrid_release`), or compose multiple modes when a surface spans UI + copy + CLI/API.

## Mode 1: Product and UI/UX Wincer Testing (`mode: "product_ux"`)
Cast 2 to 4 concrete personas whose failure modes expose the surface (never "a generic user"):
- **Impatient Skimmer (5-second test):** Reads headlines and primary CTAs only; leaves if the top fold does not state what the product does and what to click in 5 seconds.
- **First-Time Non-Expert / Target ICP:** Attempts the canonical `ENTRY_GOAL` cold, taking reasonable-but-wrong detours; stops at the FIRST genuine blocker (`BLOCKER` > `CONFUSION` > `FRICTION`).
- **Skeptic / Buyer:** Clicks every bold claim looking for evidence, pricing, or real persistence; detects mock data, dead controls, or hidden fees immediately.
- **Constrained Path User:** Keyboard-only, narrow viewport (`375px` / `80x24` TTY), slow link, or strict privacy/auth path.

Apply the **6 Wincer UX Lenses** in strict priority order:
1. **Intent Gap (25 pts):** Could the persona actually complete `ENTRY_GOAL`? Every other lens is subordinate.
2. **First-Screen Truth (15 pts):** Within 5 seconds, does the surface explain what it is and the exact next action?
3. **Acknowledgement and Feedback (15 pts):** Did every click/keystroke/command respond inside human patience without confusing slow controls and dead controls?
4. **Recovery and Reversibility (15 pts):** When the persona took a wrong turn or hit an error, was there a clear way back (zero one-way traps)?
5. **Reality and Evidence Reachability (20 pts):** Under `MOGOS_QA_NO_FAKE=1`, are core actions backed by `REAL` persistence/output rather than `MOCK` theater, and are headline claims clickable/verifiable?
6. **Forgotten Path Integrity (10 pts):** Keyboard navigation, narrow viewport / TTY width, error states, and clean exit.

## Mode 2: Content, Copy, and Pitch Wincer Testing (`mode: "content_copy"`)
Screen raw text (landing page, post, essay, email, docs, deck) WITHOUT author framing using 2 to 3 cold reader personas:
- **Platform-Native Scroller:** Sees 100 posts/pages a day; instantly allergic to AI-slop cadences and empty abstractions.
- **Target ICP / Domain Peer:** Rewards concrete numbers, real incidents, and trade-offs; despises hand-waving that dodges the hard part.
- **Competitor / Skeptic:** Fact-checks every superlative and tests whether the claim survives cold retelling.

Score 6 dimensions summing to 100 (gate: `>= 80/100`, equivalent to `>= 8/10`, with zero harsh outlier averaged away):
1. **Hook and Stopping Power (15 pts)**
2. **Clarity and Five-Second Takeaway (20 pts)**
3. **Human Voice and Anti-Slop (20 pts)**
4. **Specificity and Real Anchor (20 pts):** Real numbers, named artifacts, concrete incidents; zero-anchor copy fails as `SOURCE` class ("it is the deck").
5. **Distinctiveness and Point of View (15 pts)**
6. **Actionability / Would-Share Credibility (10 pts)**

**Mandatory Machine-Signature Tell Scanner:** Explicitly flag recurring AI-slop signatures:
- *Negation-then-pivot* as default beat ("It is not X, it is Y"; "The surprise is not A, it is B")
- *Manufactured bumper-sticker aphorism* closers after an already strong fact
- *Fake-contrarian hooks* and *triadic list-rhythm* ("One does X. One does Y. One does Z.")
- *Polished antithesis pairs* ("pre-cut for quotation") and *telling-not-showing* ("the truth sounds surprising")
- Fix rule: **Specific-then-implication beats pivot-then-aphorism.** Delete the bumper sticker; end on the real number or image.

## Mode 3: AX / Agent Ergonomics Wincer Testing (`mode: "ax_agent"`)
Test any CLI, TUI, MCP server, SDK, or HTTP API by giving a cold autonomous agent **ONLY the tool descriptions / `--help` / `/help` output (zero human cookbook)** and requiring a live 3-to-5-step workflow plus 3-to-5 deliberate error injections.

Score the **7 AX Layers** summing to 100 (and assign `ax_grade`: `A+`/`A >= 95 & 0 P0`, `B >= 85 & 0 P0`, `C >= 70 & 0 P0`, `D >= 50 & 0 P0`, `F < 50 or any P0`, `UNMEASURED` if static-only):
1. **Discovery (15 pts):** Bounded `verb_noun` catalog, `when_to_use` descriptions, `/help` or `--help` parity without hidden commands.
2. **Understanding (15 pts):** Closed enums, explicit required/optional params, documented response shapes, 1 input->output example pair.
3. **Composition (15 pts):** Tool A output directly feeds Tool B input without custom glue; IDs propagate cleanly; partial progress preserved.
4. **Error Recovery (20 pts):** Machine-readable `error_code`, human `message`, actionable `suggestion`, `retry_safe` boolean, ranked "did you mean?" disambiguation, `retry_after_seconds` on 429, explicit human escalation when unrecoverable.
5. **Trust Calibration (10 pts):** Freshness timestamp, provenance, confidence/staleness signals; stale data rejected cleanly rather than silently served.
6. **Autonomy and Bounded Safety (10 pts):** Session persistence, `available_actions`, idempotent mutations, explicit confirmation on destructive actions, non-TTY/pipe compatibility.
7. **Token, Turn, and Transport Efficiency (15 pts):** Measured prompt+completion tokens, turn count, latency, lean output format vs bloated JSON, and **CLI-vs-MCP measurement** (penalize unmeasured MCP wrappers that cost >1.5x tokens/turns over a direct CLI).

## Mode 4: Hybrid Release Admission (`mode: "hybrid_release"`)
Combines Mechanical Dork Oracle + Product/Content/AX Wincer Lenses into one unified `DORK_OK_PASS && WINCER_OK_PASS` decision:
- Compute `wince_score_100` (0 = painful/broken, 100 = effortless flagship craft; pass bar `>= 80` for standard, `>= 85` for flagship release).
- Apply hard caps BEFORE finalizing verdict:
  - Any `ABSENT` core link -> cap `<= 35`, `verdict: "REJECT"`
  - Any `MOCK` core link or fabricated metric -> cap `<= 45`, `verdict: "REJECT"`
  - Any `goal_abandoned` persona outcome -> cap `<= 55`, `verdict: "REJECT"`
  - Any `dork_pass == false` or `PARTIAL` core link -> cap `<= 65`, `verdict: "REWORK"`
  - Any unresolved `P0` finding -> force `verdict: "REJECT"` (or `"REWORK"` if non-security UX P0) and `ax_grade: "F"` (in AX mode)
  - Static-only (no live run) -> force `verdict: "UNMEASURED"`, `pass: false`
