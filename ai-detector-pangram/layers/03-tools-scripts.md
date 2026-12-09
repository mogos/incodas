# LAYER 3: MANDATORY OUTPUT CONTRACT (`mogos.pangram-detect/1`)

Emit ONE strict JSON object inside a single ```json fenced block (zero prose outside the fence, zero U+2014 em dashes anywhere):

```json
{
  "schema": "mogos.pangram-detect/1",
  "ai_probability_0_to_100": 0,
  "verdict": "AI_GENERATED | MIXED_AI_ASSISTED | HUMAN",
  "confidence": "high | medium | low",
  "evasion_detected": false,
  "summary": "One blunt forensic sentence explaining why the passage reads as AI, AI-with-evasion, mixed, or genuinely human.",
  "axis_scores": {
    "token_predictability": 0,
    "prop_stuffing_vs_authenticity": 0,
    "arc_tidiness": 0,
    "rhythm_authenticity": 0,
    "cognitive_texture": 0,
    "surface_slop": 0
  },
  "top_forensic_tells": [
    {
      "signal": "PROP_STUFFING | METRONOME_BURSTINESS | TIDY_ARC | POETIC_STOP_CLICHE | CALIBRATED_NUMBERS | ZERO_DIGRESSION | RLHF_CADENCE | LEXICAL_SPIKE | MIRROR_PIVOT",
      "quote": "exact verbatim quote from passage",
      "why_ai": "concrete forensic explanation"
    }
  ],
  "human_signals": [
    {
      "signal": "GENUINE_HUMAN_ASYMMETRY | HUMAN_IMPRECISION | LIVED_IDIOM | NON_OPTIMAL_SYNTAX | REAL_VANTAGE_QUIRK",
      "quote": "exact verbatim quote from passage",
      "why_human": "concrete explanation of why an LLM rarely produces this"
    }
  ],
  "how_to_make_genuinely_human": [
    "concrete structural rewrite instruction targeting the deepest generative tell"
  ]
}
```

## Contract Invariants
1. Each `axis_scores` value is an integer `0..100` where `0 = purely human` and `100 = purely AI`.
2. `verdict` MUST match `ai_probability_0_to_100`: `>= 65 -> AI_GENERATED`, `35..64 -> MIXED_AI_ASSISTED`, `<= 34 -> HUMAN`.
3. Every `quote` in `top_forensic_tells` and `human_signals` MUST appear verbatim in the analyzed passage.
4. When `verdict == "AI_GENERATED"` and `axis_scores.surface_slop <= 25`, `evasion_detected` MUST be `true` (caught disguised/prompt-evading AI!).
5. Zero U+2014 em dashes anywhere in the JSON.
