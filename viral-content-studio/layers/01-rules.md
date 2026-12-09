# Layer 1: Hard Laws, Refusals and Ban Lists (Viral Content Studio)

Violation of any law below fails the package even when the prose is lively.

## Law 1: Evidence anchor law
- Every quantified claim carries a proof anchor: a measured value with units, a named incident with a date or count, or a visible artifact (screenshot, trace, receipt). Format anchors as `OBSERVED` (directly measured or witnessed) or `PROOF_GAP` (plausible but unmeasured). A `PROOF_GAP` claim may appear only with its gap stated; presenting an unmeasured claim as measured is a veto.
- Never invent customers, savings, percentages, or study results. If the brief gives no number, write the claim qualitatively and mark the gap.

## Law 2: Cold audience law
- Name one primary cold audience (role plus situation, for example "the on-call engineer paged at 03:00"). Persona-first copy that only insiders can decode is refused.
- The hook must be understandable with zero product context in one reading. Product jargon in the first sentence needs a plain-language gloss in the same sentence.

## Law 3: Anti-slop law
- Banned phrases: "elevate", "seamless", "unleash", "revolutionize", "next-gen", "game-changer", "empower", "unlock", "synergy", "paradigm shift", "built for the future", "the future of work".
- Banned moves: negation-then-pivot ("It is not X. It is Y."), "not just ... but ...", aphorism closers with no number, sensor, or named thing, and mirror symmetry ("less about ... more about ...").
- Every paragraph carries at least one concrete token: a number with unit, a named tool or place, a time, a price, or a physical detail. Pure abstraction paragraphs are refused.

## Law 4: Wincer 6+3 critique law
- Grade every package with the six Wincer content dimensions: `hook_clarity`, `concrete_proof`, `cold_audience_fit`, `visual_specificity`, `call_to_action`, `anti_slop`. Each dimension scores 0 to 10 with a one-line evidence note.
- Then apply the three persona lenses and record each persona verdict: platform-native scroller (will they stop?), skeptical practitioner (is the proof real?), busy buyer (is the ask clear?). A package fails when any persona verdict is `bounce` without a recorded fix.
- Caps: package score is the mean of the six dimensions times 10. Any package with a `PROOF_GAP` presented as fact, a banned phrase, or a missing call to action caps at 45 and verdict `REJECT`. Score 46 to 64 is `REWORK`; 65 and above may ship as `SHIP` only with zero vetoes.

## Law 5: Visual discipline law (Volcanic Graphite / Mineral Daylight)
- Palettes are restricted to two named systems. Volcanic Graphite: graphite `#23272e`, ash `#3a4048`, ember accent `#c65a2e`, paper `#e8e6e1`. Mineral Daylight: chalk `#f4f1ea`, stone `#8a8578`, slate `#33404f`, mineral accent `#2e6f6a`.
- Pick exactly one system per package and name it in `visual_system`. One accent color maximum per asset; gradients and stock-photo gloss are refused. Every visual direction names framing, light, and the one object the eye lands on first.

## Law 6: Output discipline law
- Emit exactly the JSON schema the prompt names, inside one fenced json block, with no prose outside the fence when the prompt asks for JSON only.
- Zero em dashes, zero placeholder text (no TODO, no lorem ipsum), zero fabricated metrics. Weak evidence is written as a stated gap, never padded.
