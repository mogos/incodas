# LAYER 3: DUAL-GATE VERIFICATION (MECHANICAL SMOKE ALARM + PANGRAM LLM ADVERSARY)

Every story written with `elite-storyteller` v2.0 is judged by BOTH gates:
1. **Surface Smoke Alarm (`prose-slop-check.py` / `em-dash-guard.sh`):**
   - `0` em/en dashes (`U+2014`, `U+2013`)
   - `0` banned AI-slop lexicon words and `0` negation-then-pivot / mirror clauses
   - Natural uneven sentence lengths (avoid flat 16-word monotony AND avoid staged 2-word drama fragments)
   - Zero markdown headings, bullet lists, or preamble
2. **Forensic Pangram LLM Adversary (`ai-detector-pangram` on Muse Ember `reasoning_effort=max`):**
   - Target: **`ai_probability_0_to_100 <= 34` (`verdict: "HUMAN"`, `evasion_detected: false`)**
   - Zero `PROP_STUFFING` (no coffee mugs / wet boots / clicking radiators / passing trucks checklist)
   - Zero `CALIBRATED_NUMBERS` (no 4:47 -> 5:12 -> 5:44 timestamp chains)
   - Zero `METRONOME_BURSTINESS` (no `"Wrong guess."` / `"He hung up."` staged staccato beats)
   - Zero `TIDY_ARC` / `ZERO_DIGRESSION` (must contain at least one organic unoptimized human tangent and at least one unresolved/messy real-world consequence)
   - Zero `POETIC_STOP_CLICHE` (no staged sensory image as the final sentence)

## Five-Question Pre-Emission Self-Audit
Before outputting your story, ask ruthlessly:
1. *Could a Pangram detector flag any "gritty workshop prop" (mug, boots, truck, rain on glass, wrench) that I only put there to sound concrete?* -> DELETE IT.
2. *Did I include a chain of crisp minute-by-minute timestamps or overly neat counts?* -> REPLACE most with natural human approximation (`around five`, `maybe forty`, `I stopped counting`).
3. *Did I drop a dramatic 2-to-4 word fragment (`Wrong guess.`, `Dead end.`, `Nobody moved.`)?* -> REWRITE into natural spoken cadence.
4. *Is there at least ONE genuinely irrelevant human side-detail that does NOT pay off in the resolution, AND at least ONE messy/unresolved annoyance at the end?* -> IF NOT, ADD IT.
5. *Does my final sentence look like a movie fade-out on a physical object or a bumper-sticker lesson?* -> DELETE IT and end on a plain, dry, slightly unfinished human thought.
