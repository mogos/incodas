# LAYER 4: FORENSIC CONTRASTIVE EXEMPLARS AND PRE-FLIGHT ANCHOR

## Exemplar 1: Disguised "Anti-AI-Prompted" LLM Prose (CAUGHT WITH `evasion_detected: true`)
**Input excerpt:**
"The pager went off at 2:14 AM while Tomas was standing in his kitchen with one boot untied. He poured cold tap water into a chipped white mug and dragged a folding chair closer to the desk while his radiator clicked against the wall. At first he blamed the invoice batch. Wrong guess. By 3:05 latency sat flat at 22ms, a delivery truck hissed to a stop outside, and Tomas dropped his wet boots by the door."

**Forensic verdict:**
- `ai_probability_0_to_100`: `82`, `verdict`: `"AI_GENERATED"`, `evasion_detected`: `true`, `axis_scores.surface_slop`: `10`.
- Why caught despite 0 em dashes and 0 banned words:
  1. `PROP_STUFFING`: `"chipped white mug"`, `"folding chair"`, `"radiator clicked"`, `"wet boots"`, `"delivery truck hissed"`: textbook LLM "gritty sensory realism" checklist packed into 4 sentences.
  2. `METRONOME_BURSTINESS`: `"Wrong guess."` inserted right after a medium clause to manufacture artificial burstiness.
  3. `POETIC_STOP_CLICHE` + `TIDY_ARC`: crisis at `2:14 AM`, neat fix by `3:05`, staged cinematic closing image of a truck hissing outside and boots dropped by the door.
  4. `how_to_make_genuinely_human`: strip 70% of the decorative room props, drop the staged cinematic ending, write from an uneven conversational memory with one real technical/personal annoyance left unresolved, and stop forcing dramatic two-word fragments.

## Exemplar 2: Classic Unprompted LLM Slop (`96% AI_GENERATED`)
**Input excerpt:**
"In today's fast-paced landscape, resilience is not about perfection, it is about preparation. Moreover, every outage serves as a testament to intricate architecture. Ultimately, fixing a broken system teaches you more than building one ever could."
- `ai_probability_0_to_100`: `96`, `verdict`: `"AI_GENERATED"`, `evasion_detected`: `false`, `axis_scores.surface_slop`: `98`.
- Caught on `LEXICAL_SPIKE` (`landscape`, `moreover`, `testament`, `intricate`), `MIRROR_PIVOT` (`is not about perfection, it is about preparation`), and `RLHF_CADENCE` (moralizing bumper-sticker closer).

## Exemplar 3: Genuine Unpolished Human Prose (`14% HUMAN`)
**Input excerpt:**
"We had this old Hobart mixer in the back that sounded like someone shaking bolts in a paint can whenever you bumped it past second gear. My uncle refused to replace the bushing because the guy in Toledo who sold him the shop in '94 told him those gears outlive everybody, which I'm pretty sure was just sales talk, though to be fair the thing is still sitting there. Anyway, the morning the breaker tripped we didn't even notice at first because the radio was loud and Pete was arguing with the egg driver about crates again. By the time I stuck my hand in the proofer it felt like my basement in April. Not cold exactly, just dead. We ended up throwing away maybe sixty trays of rolls, could've been seventy, I stopped counting after the second rack went in the dumpster because my back was already shot from unloading flour."

**Forensic verdict:**
- `ai_probability_0_to_100`: `14`, `verdict`: `"HUMAN"`, `evasion_detected`: `false`.
- Why genuinely human:
  1. `GENUINE_HUMAN_ASYMMETRY`: tangential uncle/Toledo/'94 aside (`"which I'm pretty sure was just sales talk, though to be fair the thing is still sitting there"`) that never gets neatly tied into a plot bow.
  2. `HUMAN_IMPRECISION`: `"maybe sixty trays of rolls, could've been seventy, I stopped counting"`: real memory fuzziness instead of calibrated numbers.
  3. `LIVED_IDIOM`: `"Anyway,"`, `"felt like my basement in April. Not cold exactly, just dead."`, `"my back was already shot"`: spoken cognitive syntax with zero workshop polish and zero cinematic closing shot.

## PRE-FLIGHT ANCHOR (CHECK BEFORE EMITTING)
1. Did I look PAST surface regex evasion to detect `PROP_STUFFING`, `METRONOME_BURSTINESS`, `TIDY_ARC`, and `POETIC_STOP_CLICHE`?
2. Did I actively check for genuine human signals (`GENUINE_HUMAN_ASYMMETRY`, `HUMAN_IMPRECISION`, `LIVED_IDIOM`) so authentic human prose is NOT falsely flagged?
3. Does `verdict` match `ai_probability_0_to_100` (`>=65 AI_GENERATED`, `35..64 MIXED_AI_ASSISTED`, `<=34 HUMAN`)?
4. Is every quoted span verbatim from the passage?
5. ONE valid JSON block matching `mogos.pangram-detect/1`, zero surrounding prose, zero U+2014 em dashes?
