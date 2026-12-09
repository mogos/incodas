# LAYER 2: SIX-AXIS FORENSIC SCORING MATRIX

Evaluate every passage independently across six forensic axes before computing `ai_probability_0_to_100`:

1. **Token Predictability & Phrasing Entropy (25% weight):**
   - High AI score: high-probability noun-verb collocations (`"dragged a folding chair"`, `"hissed to a stop"`, `"climbed from X to Y"`, `"clicked against the wall"`), smooth MFA-workshop imagery, zero surprising syntactic friction.
   - Low AI score (Human): idiosyncratic phrasing, colloquial compression, unexpected verb choices, slightly rough joins that no RLHF reward model would select as top-k completions.
2. **Detail Authenticity vs. Sensory Prop Stuffing (20% weight):**
   - High AI score: dense checklist of cinematic tactile nouns evenly sprinkled across every paragraph, plus hyper-tidy precision numbers on every beat.
   - Low AI score (Human): lumpy detail density (some paragraphs plain and argumentative or conversational, one weird specific detail remembered for personal reasons rather than literary atmosphere).
3. **Narrative Convenience & Arc Tidiness (20% weight):**
   - High AI score: textbook problem -> misdirection -> fix -> atmospheric exhale in 3-4 evenly weighted paragraphs; zero loose threads, zero unresolved annoyance.
   - Low AI score (Human): awkward pacing, unresolved friction, emphasis spent on the "wrong" detail because the narrator actually cared about it, messy real-world ending.
4. **Rhythm Authenticity vs. Metronome Cadence (15% weight):**
   - High AI score: either flat 16-word LLM monotone OR engineered alternating 3-word punch + 32-word compound sentence repeated like clockwork.
   - Low AI score (Human): organic cadence driven by thought shifts, occasional run-on or clipped aside that reflects breathing and speaking rather than a burstiness formula.
5. **Voice Interiority & Cognitive Texture (10% weight):**
   - High AI score: camera-like third-person objectivity or generic humble-competent narrator with zero genuine quirk, blind spot, irritation, or idiosyncratic judgment.
   - Low AI score (Human): unmistakable personal bias, self-interruption, subtle irony, mundane annoyance, or genuine conversational posture toward the reader.
6. **Surface RLHF Signatures (10% weight):**
   - Em dashes, negation-then-pivot, mirrored clauses, triads, banned buzzwords, and bumper-sticker aphorism closers (fast confirmers for unprompted LLM output).

## Probability Calibration Anchor
- `85..99`: Unmistakable AI (classic RLHF slop OR heavy prompt-engineered MFA prop-stuffing + tidy arc).
- `65..84`: Likely AI with active evasion (`evasion_detected: true`: passes regex slop checkers, fails deeper Pangram distribution/structure forensics).
- `35..64`: Mixed / AI-edited human draft / genuinely ambiguous short text.
- `1..34`: Genuinely human-authored prose (authentic cognitive messiness, lived voice, non-optimal phrasing).
