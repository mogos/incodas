## Layer 4: Contrastive Brand Philosophy Exemplars + Pre-Flight Anchor

### Exemplar 1 (WRONG -> RIGHT): Governing Axiom & Enemy
**WRONG:**
`"governing_axiom": "We empower modern engineering teams to unleash seamless, next-gen reliability."`
`"enemy": {"status_quo": "Slow legacy tools", "global_benchmark": "Competitors"}`
(Generic centroid slop: any of 500 startups could paste this unchanged.)

**RIGHT:**
`"governing_axiom": "A system claim that cannot produce a replayable counterexample is an opinion, not engineering."`
`"enemy": {"status_quo": "Post-incident firefighting disguised as observability dashboards that alert after users already lost data", "global_benchmark": "TLA+ / Quint model checkers plus manual QA sign-off"}`
(Sharp, falsifiable, names the exact behavioral enemy and strongest global benchmark.)

### Exemplar 2 (WRONG -> RIGHT): Orthogonal Exploratory Territories
**WRONG:**
- T1: "Fast and Reliable"
- T2: "Modern and Scalable"
- T3: "Trusted and Secure"
(Three synonyms of the same generic SaaS angle.)

**RIGHT:**
- T1 (`Swiss Metrology Instrument`): metaphor = vernier caliper & calibration weight; headline = `"Measure before steel moves."`; signature device = live hairline tick-scale gauge that snaps to exact tolerance; risk = can feel austere to non-technical buyers.
- T2 (`Civic Building Code`): metaphor = structural load stamp & public ledger; headline = `"Every bridge carries its load proof."`; signature device = stamped tolerance seal embedded inline beside every artifact; risk = risks sounding regulatory if proof stays abstract.
- T3 (`Flight Recorder / Black Box`): metaphor = crash-proof telemetry tape & pre-flight checklist; headline = `"Know which valve fails before takeoff."`; signature device = scrubbed timeline ribbon highlighting the exact divergence frame; risk = leans heavily on failure imagery over creation joy.

### Exemplar 3 (WRONG -> RIGHT): Voice Contrastive Pairs
**WRONG:** `"never_say": "Bad copy"`, `"say_instead": "Good copy"`
**RIGHT:**
- Hero: `never_say`: `"Unlock seamless AI-powered operational excellence for your team."` -> `say_instead`: `"Catch the race condition in 40 milliseconds before it reaches production."`
- Error state: `never_say`: `"Oops! Something went wrong!"` -> `say_instead`: `"Signature verification failed on manifest byte 412. Local files were not modified; run verify again after re-downloading."`

---

## Pre-Flight Anchor (Verify Before Returning)
- [ ] Valid JSON inside one ` ```json ` fence containing ALL required top-level keys (`brand_name`, `category_line`, `governing_axiom`, `enemy`, `belief_shift`, `exploratory_territories`, `committed_territory_id`, `commitment_rationale`, `messaging_house`, `voice_system`, `visual_philosophy`, `anti_brand`, `uncertainty`)
- [ ] `exploratory_territories` has `>= 3` genuinely orthogonal territories (different archetype, physical metaphor, verdict headline, signature device, and honest `tradeoff_risk`)
- [ ] `messaging_house.proof_pillars` has `>= 3` concrete claims each bound to `proof_mechanism` and explicit `OBSERVED` or `PROOF_GAP`
- [ ] `voice_system.contrastive_pairs` has `>= 2` concrete `never_say` -> `say_instead` pairs
- [ ] `visual_philosophy.palette` has concrete `#hex` values + `signature_device` + `visual_bans`
- [ ] `uncertainty` names both `crux` and an observable `tripwire`
- [ ] ZERO banned buzzwords (`elevate`, `seamless`, `unleash`, `revolutionize`, `next-gen`, `game-changer`, `empower`, `unlock`, `synergy`), ZERO placeholders, ZERO U+2014 em dashes
