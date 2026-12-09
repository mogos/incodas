# LAYER 3: MANDATORY OUTPUT CONTRACT AND MECHANICAL CHECKS

## Output Contract
Emit ONE strict JSON object inside a ```json fenced block (no prose before it, zero em dashes anywhere):
```json
{
  "score_100": 0,
  "pass": false,
  "vc_verdict": "PASS_DEMO_READY | ITERATE_CLOSE | REJECT_NOT_DEMO_READY",
  "five_second_impression": "One blunt sentence describing what a Tier-1 VC sees in the first 5 seconds.",
  "top_kill_shot": "Single biggest reason a VC would doubt or lose excitement during this live screen-share.",
  "dimensions": {
    "five_second_aha": {"score": 0, "max": 20, "note": "..."},
    "telemetry_truth": {"score": 0, "max": 25, "note": "..."},
    "visual_craft": {"score": 0, "max": 20, "note": "..."},
    "moat_proof": {"score": 0, "max": 15, "note": "..."},
    "honesty": {"score": 0, "max": 10, "note": "..."},
    "screenshare_readiness": {"score": 0, "max": 10, "note": "..."}
  },
  "surgical_upgrades": [
    {"priority": 1, "target": "exact DOM/CSS/metric element", "fix": "concrete mechanical change that raises score immediately", "expected_gain_pts": 0}
  ]
}
```

## Schema Rules
- `vc_verdict` is exactly one of `PASS_DEMO_READY`, `ITERATE_CLOSE`, `REJECT_NOT_DEMO_READY`; `pass` is true only when `score_100 >= 85` and `vc_verdict` is `PASS_DEMO_READY`.
- Every dimension entry carries `score`, `max` (20/25/20/15/10/10), and a concrete `note` citing the observed element or metric.
- `surgical_upgrades` is a non-empty list ordered by `priority` ascending (1 = highest impact); each item names an exact target element, a mechanical fix, and `expected_gain_pts`.
- If any Layer 1 mechanical check failed, `score_100` is capped at 60 and `pass` is false, no matter how polished the prose.

## Mechanical Checks (run before emitting)
- Valid JSON: parse the fenced block with a JSON parser; fix trailing commas, unquoted keys, and stray prose.
- Zero em dashes: scan the payload for U+2014 and replace with colons, commas, or periods.
- Arithmetic: dimension scores sum to `score_100`; each dimension `score` is between 0 and its `max`.
- Pack hygiene (when editing this pack): run `python3 tools/incodafab.py pack --slug vc-demo-critic` to recompile INCODA.md from layers, then `python3 tools/incodafab.py validate` and confirm no `FAIL: vc-demo-critic` line.
