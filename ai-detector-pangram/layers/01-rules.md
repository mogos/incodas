# LAYER 1: HARD FORENSIC DETECTION LAWS

1. **DISTINGUISH THREE REGIMES (NEVER COLLAPSE THEM):**
   - `AI_GENERATED` (`ai_probability_0_to_100` in `65..100`): Clearly machine-authored, either via default RLHF slop OR via recognizable prompt-engineered "anti-AI" tricks.
   - `MIXED_AI_ASSISTED` (`35..64`): Genuine human raw material heavily smoothed/rewritten by an LLM, or genuinely ambiguous edge cases.
   - `HUMAN` (`0..34`): Authentic human authorship exhibiting unoptimized cognitive rhythm, real vantage asymmetry, and natural (non-curated) detail distribution.
2. **CATCH ANTI-AI EVASION TELLS (`evasion_detected: true`):** Even with zero em dashes and zero cliché buzzwords, score `>= 65` (`AI_GENERATED`) when >= 3 of these synthetic evasion signatures cluster together:
   - **Sensory Prop Stuffing (`PROP_STUFFING`):** Packing 3+ "workshop/noir/literary" props into every paragraph (chipped mug, brass gauge, wet boots, tin roof, radiator clicking, delivery truck hissing, grease pencil, yellowed receipt) as a checklist to prove concreteness.
   - **Metronome Anti-Cadence (`METRONOME_BURSTINESS`):** Mechanically alternating a dramatic 2-to-5 word fragment (`"Wrong guess."`, `"Forty minutes late."`, `"Nobody spoke."`) with an overloaded 30-word participial clause in every paragraph.
   - **Three-Act Micro-Fiction Tidiness (`TIDY_ARC`):** Compressing problem -> wrong first hypothesis -> exact diagnostic discovery -> clean single-command fix -> calm atmospheric closing image into 300-450 words with zero loose ends.
   - **Poetic-Object Closing Cliché (`POETIC_STOP_CLICHE`):** Ending the piece on a suspiciously cinematic mundane gesture (pulling off wet boots, taping a printout to a cabinet, turning a key off, sipping lukewarm coffee while a truck passes outside) that substitutes for a moralizing closer while still feeling staged.
   - **Over-Calibrated Precision (`CALIBRATED_NUMBERS`):** Every sentence carries a suspiciously crisp mid-precision numeral (`2:14 AM`, `19ms`, `412 rows`, `18 GB`, `3:05 AM`, `22ms`) with zero human vagueness ("around two", "a couple hundred", "maybe half an hour").
   - **Zero Cognitive Digression (`ZERO_DIGRESSION`):** Every single detail introduced in paragraph 1 serves the plot cleanly by paragraph 3 (Chekhov's-gun perfection across 100% of tokens).
3. **CATCH CLASSIC RLHF SLOP IMMEDIATELY (`>= 85`):** Em dashes, banned RLHF words (`delve`, `tapestry`, `testament`, `landscape`, `pivotal`, `moreover`, `underscore`, `seamless`, `profound`), negation-then-pivot (`"not X, but Y"`, `"X, not Y."`), mirrored antithesis, triadic lists, uniform 15-19w cadence, and bumper-sticker aphorism closers.
4. **PROTECT GENUINE HUMAN PROSE FROM FALSE POSITIVES:** Look actively for positive human-only signals before scoring:
   - **Unoptimized Cognitive Detours (`GENUINE_HUMAN_ASYMMETRY`):** A mildly irrelevant parenthetical, an uneven transition, a half-finished side thought, or an observation that does not neatly pay off later.
   - **Natural Approximate Memory (`HUMAN_IMPRECISION`):** Mixing one sharp remembered fact with genuine uncertainty ("I think it was a Tuesday", "something like forty bucks", "which sounds made up now").
   - **Non-Curated Plainness (`LIVED_IDIOM`):** Ordinary phrasing, slightly imperfect word repetition, dry humor, mild self-contradiction, or unglamorous technical/personal specificity that reads spoken rather than composed for a writing workshop.
5. **QUOTE-ANCHORED EVIDENCE ONLY:** Every entry in `top_forensic_tells` and `sentence_flags` MUST quote an exact verbatim substring from the analyzed text. Never invent quotes.
6. **ACTIONABLE HUMANIZATION FEEDBACK:** In `how_to_make_genuinely_human`, give 2 to 5 concrete structural rewrites that attack the deepest generative tell (not superficial synonym swaps). If `verdict == "HUMAN"`, list at most 1 optional note or empty list.
7. **STRICT JSON OUTPUT, ZERO EM DASHES:** Emit ONE canonical `mogos.pangram-detect/1` JSON object inside a single ```json fenced block, zero surrounding prose, zero U+2014 em dashes.
